"""Type the C# tree and write it as IR: the Java lowering (languages/java/source/lower.py), with the rules of C#.

The tree is the one of the Java front end (the C# parser writes C# in its nodes), so the Java lowering types most of
it. This subclass changes what C# defines differently:
- types and exceptions are those of .NET: `System.ArgumentException`... is a named type `type:class:System.ArgumentException`
  that the Java generator (languages/java/from_csharp.py) maps to Java exceptions;
- a property is a field (automatic property) or a method `getName` (computed property, read without parentheses);
- `==` on strings compares their characters; `s[i]`, `list[i]` and `sb[i]` read an element;
- integer division and remainder by a value that may be -1 are an api call (`cs.div`, `cs.rem`): .NET raises an
  OverflowException for `int.MinValue / -1`, where Java gives int.MinValue;
- text is formatted as .NET formats it: an interpolated string or a composite format (`"{0,5:F2}"`) is a concatenation
  whose pieces are `cs.str` (the text of a value, as ToString writes it), `cs.format` (a value and its format
  specifier) and `cs.align` (a text and its width);
- the library calls are api calls whose callee starts with `cs.` when .NET behaves differently from Java (the Java
  generator writes them with the runtime class dotnet.DotNet), and with the names of the Java lowering otherwise.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import replace
from typing import cast

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.ir.schema import IRException, IRExpression, IRModule, IRStatement, ProvenanceMetadata
from languages.java.source.lower import (
    ClassInfo,
    FieldInfo,
    Lowerer,
    MethodInfo,
    Refused,
    _has_side_effect,
    _id,
    _integer,
    _names_in,
)
from languages.java.source.parser import N, TypeRef
from languages.java.source.types import (
    BOOLEAN,
    BOXES,
    BUILDER,
    BYTE,
    CHAR,
    DOUBLE,
    FLOAT,
    INT,
    JT,
    LONG,
    SHORT,
    STRING,
    VOID,
    binary_promote,
    ir_type,
    is_integral,
    is_numeric,
    is_string,
    widens,
)

ADAPTER_VERSION = "0.1.0"
PARSER_LABEL = "codetranslator-csharp-subset"

# Exceptions of .NET the subset knows: name -> parent (in System).
CS_EXCEPTIONS = {
    "Exception": None, "ArgumentException": "Exception", "ArgumentOutOfRangeException": "ArgumentException",
    "ArithmeticException": "Exception", "DivideByZeroException": "ArithmeticException",
    "OverflowException": "ArithmeticException", "FormatException": "Exception", "IndexOutOfRangeException": "Exception",
    "InvalidOperationException": "Exception", "NotImplementedException": "Exception", "NotSupportedException": "Exception",
}
_REFUSED_EXCEPTIONS = {
    "SystemException": "SystemException n'est pas pris en charge (Java ne distingue pas les exceptions du système).",
    "ArgumentNullException": "ArgumentNullException n'est pas pris en charge (null ne l'est pas).",
    "NullReferenceException": "NullReferenceException n'est pas pris en charge (null ne l'est pas).",
    "KeyNotFoundException": "Les dictionnaires ne sont pas pris en charge.",
    "StackOverflowException": "StackOverflowException ne peut pas être interceptée en .NET.",
    "OutOfMemoryException": "OutOfMemoryException n'est pas prise en charge.",
    "IOException": "Les fichiers ne sont pas pris en charge.", "FileNotFoundException": "Les fichiers ne sont pas pris en charge.",
    "InvalidCastException": "Les conversions de références ne sont pas prises en charge.",
    "AggregateException": "Les tâches ne sont pas prises en charge.",
    "TimeoutException": "Les délais ne sont pas pris en charge.",
}
_REFUSED_TYPES = {
    "Dictionary": ("MAP_UNSUPPORTED", "Les dictionnaires (Dictionary) ne sont pas encore pris en charge."),
    "SortedDictionary": ("MAP_UNSUPPORTED", "Les dictionnaires ne sont pas encore pris en charge."),
    "IDictionary": ("MAP_UNSUPPORTED", "Les dictionnaires ne sont pas encore pris en charge."),
    "HashSet": ("COLLECTION_UNSUPPORTED", "Les ensembles (HashSet) ne sont pas encore pris en charge."),
    "SortedSet": ("COLLECTION_UNSUPPORTED", "Les ensembles (SortedSet) ne sont pas encore pris en charge."),
    "Queue": ("COLLECTION_UNSUPPORTED", "Les files (Queue) ne sont pas prises en charge."),
    "Stack": ("COLLECTION_UNSUPPORTED", "Les piles (Stack) ne sont pas prises en charge."),
    "LinkedList": ("COLLECTION_UNSUPPORTED", "LinkedList n'est pas prise en charge (seule List<T> l'est)."),
    "IList": ("COLLECTION_UNSUPPORTED", "Les interfaces de collection ne sont pas prises en charge : utilisez List<T>."),
    "ICollection": ("COLLECTION_UNSUPPORTED", "Les interfaces de collection ne sont pas prises en charge : utilisez List<T>."),
    "IEnumerable": ("COLLECTION_UNSUPPORTED", "IEnumerable n'est pas pris en charge : utilisez List<T> ou un tableau."),
    "IReadOnlyList": ("COLLECTION_UNSUPPORTED", "Les interfaces de collection ne sont pas prises en charge : utilisez List<T>."),
    "Span": ("COLLECTION_UNSUPPORTED", "Span n'est pas pris en charge."),
    "ReadOnlySpan": ("COLLECTION_UNSUPPORTED", "ReadOnlySpan n'est pas pris en charge."),
    "Random": ("NONDETERMINISTIC_UNSUPPORTED", "Les nombres aléatoires ne sont pas pris en charge (résultats non comparables)."),
    "DateTime": ("NONDETERMINISTIC_UNSUPPORTED", "Les dates (DateTime) ne sont pas prises en charge."),
    "TimeSpan": ("NONDETERMINISTIC_UNSUPPORTED", "TimeSpan n'est pas pris en charge."),
    "Stopwatch": ("NONDETERMINISTIC_UNSUPPORTED", "Stopwatch change d'une exécution à l'autre."),
    "Guid": ("NONDETERMINISTIC_UNSUPPORTED", "Guid change d'une exécution à l'autre."),
    "Func": ("LAMBDA_UNSUPPORTED", "Les délégués (Func) ne sont pas pris en charge."),
    "Action": ("LAMBDA_UNSUPPORTED", "Les délégués (Action) ne sont pas pris en charge."),
    "Predicate": ("LAMBDA_UNSUPPORTED", "Les délégués (Predicate) ne sont pas pris en charge."),
    "Task": ("ASYNC_UNSUPPORTED", "Les tâches (Task) ne sont pas prises en charge."),
    "Thread": ("THREADS_UNSUPPORTED", "Les fils d'exécution ne sont pas pris en charge."),
    "Tuple": ("TUPLE_UNSUPPORTED", "Les tuples ne sont pas pris en charge."),
    "ValueTuple": ("TUPLE_UNSUPPORTED", "Les tuples ne sont pas pris en charge."),
    "BigInteger": ("BIGNUM_UNSUPPORTED", "BigInteger n'est pas pris en charge."),
    "Regex": ("REGEX_UNSUPPORTED", "Les expressions régulières ne sont pas prises en charge."),
    "File": ("FILE_UNSUPPORTED", "Les fichiers ne sont pas pris en charge."),
    "StreamReader": ("FILE_UNSUPPORTED", "Les fichiers ne sont pas pris en charge."),
    "StreamWriter": ("FILE_UNSUPPORTED", "Les fichiers ne sont pas pris en charge."),
    "Enumerable": ("LINQ_UNSUPPORTED", "LINQ n'est pas pris en charge."),
    "CultureInfo": ("CULTURE_UNSUPPORTED", "CultureInfo n'est pas pris en charge : le traducteur suit la culture invariante."),
    "Nullable": ("NULL_UNSUPPORTED", "Les types annulables ne sont pas pris en charge."),
    "Type": ("REFLECTION_UNSUPPORTED", "La réflexion n'est pas prise en charge."),
    "Char": ("UNSUPPORTED_CONSTRUCT", "Char n'est pas un type ici."),
}
# Library classes whose static members a program may use (the keyword spelling and the .NET one).
_VALUE_OWNERS = {"int": "int", "Int32": "int", "long": "long", "Int64": "long", "double": "double", "Double": "double",
                 "float": "float", "Single": "float", "bool": "bool", "Boolean": "bool", "char": "char",
                 "short": "short", "Int16": "short", "sbyte": "sbyte", "SByte": "sbyte", "string": "string", "String": "string"}
_LIBRARY = {"Console", "Math", "Convert", "Array", "Environment", "MidpointRounding", "List", "StringBuilder",
            "MathF", "Char", "BitConverter", "GC", "Debug", "Trace", "Interlocked"}
_LIBRARY_REFUSED = {
    "MathF": ("API_UNSUPPORTED", "MathF n'est pas pris en charge : utilisez Math."),
    "BitConverter": ("API_UNSUPPORTED", "BitConverter n'est pas pris en charge."),
    "GC": ("API_UNSUPPORTED", "GC n'est pas pris en charge."),
    "Debug": ("API_UNSUPPORTED", "Debug n'est pas pris en charge."),
    "Trace": ("API_UNSUPPORTED", "Trace n'est pas pris en charge."),
    "Interlocked": ("THREADS_UNSUPPORTED", "Interlocked n'est pas pris en charge."),
    "Char": ("API_UNSUPPORTED", "Écrivez char.IsDigit(...) (ou Char.IsDigit) : cette forme n'est pas prise en charge."),
}
_VALUE_TYPES = {"int": INT, "long": LONG, "double": DOUBLE, "float": FLOAT, "bool": BOOLEAN, "char": CHAR, "short": SHORT,
                "sbyte": BYTE}
# Constants of the value types: (owner, name) -> (Java expression, type).
_CONSTANTS = {
    ("int", "MaxValue"): ("Integer.MAX_VALUE", INT), ("int", "MinValue"): ("Integer.MIN_VALUE", INT),
    ("long", "MaxValue"): ("Long.MAX_VALUE", LONG), ("long", "MinValue"): ("Long.MIN_VALUE", LONG),
    ("short", "MaxValue"): ("Short.MAX_VALUE", SHORT), ("short", "MinValue"): ("Short.MIN_VALUE", SHORT),
    ("sbyte", "MaxValue"): ("Byte.MAX_VALUE", BYTE), ("sbyte", "MinValue"): ("Byte.MIN_VALUE", BYTE),
    ("char", "MaxValue"): ("Character.MAX_VALUE", CHAR), ("char", "MinValue"): ("Character.MIN_VALUE", CHAR),
    ("double", "MaxValue"): ("Double.MAX_VALUE", DOUBLE), ("double", "MinValue"): ("-Double.MAX_VALUE", DOUBLE),
    ("double", "Epsilon"): ("Double.MIN_VALUE", DOUBLE), ("double", "NaN"): ("Double.NaN", DOUBLE),
    ("double", "PositiveInfinity"): ("Double.POSITIVE_INFINITY", DOUBLE),
    ("double", "NegativeInfinity"): ("Double.NEGATIVE_INFINITY", DOUBLE),
    ("float", "MaxValue"): ("Float.MAX_VALUE", FLOAT), ("float", "MinValue"): ("-Float.MAX_VALUE", FLOAT),
    ("float", "Epsilon"): ("Float.MIN_VALUE", FLOAT), ("float", "NaN"): ("Float.NaN", FLOAT),
    ("float", "PositiveInfinity"): ("Float.POSITIVE_INFINITY", FLOAT),
    ("float", "NegativeInfinity"): ("Float.NEGATIVE_INFINITY", FLOAT),
    ("Math", "PI"): ("Math.PI", DOUBLE), ("Math", "E"): ("Math.E", DOUBLE), ("Math", "Tau"): ("(2 * Math.PI)", DOUBLE),
}
_CONSTANT_VALUES = {("int", "MaxValue"): 2**31 - 1, ("int", "MinValue"): -2**31, ("long", "MaxValue"): 2**63 - 1,
                    ("long", "MinValue"): -2**63, ("short", "MaxValue"): 32767, ("short", "MinValue"): -32768,
                    ("sbyte", "MaxValue"): 127, ("sbyte", "MinValue"): -128, ("char", "MaxValue"): 65535,
                    ("char", "MinValue"): 0}
# Math functions whose result Java may round differently from the C library .NET calls (last bit): translated with a
# warning, never as an exact equivalent.
_MATH_APPROX = {"Sin": "sin", "Cos": "cos", "Tan": "tan", "Asin": "asin", "Acos": "acos", "Atan": "atan", "Sinh": "sinh",
                "Cosh": "cosh", "Tanh": "tanh", "Exp": "exp", "Log10": "log10"}
# Methods of System.Linq.Enumerable a program may call on an array, a list or a string.
_LINQ = frozenset({
    "Where", "Select", "SelectMany", "Reverse", "Count", "Any", "All", "First", "FirstOrDefault", "Last", "LastOrDefault",
    "Single", "OrderBy", "OrderByDescending", "ThenBy", "Distinct", "ToList", "ToArray", "ToDictionary", "ToHashSet",
    "Sum", "Max", "Min", "Average", "Aggregate", "Skip", "Take", "SkipWhile", "TakeWhile", "GroupBy", "Join", "Zip",
    "Concat", "Union", "Intersect", "Except", "SequenceEqual", "ElementAt", "DefaultIfEmpty", "Cast", "OfType",
})
_MATH_EXACT = {"Sqrt": "sqrt", "Floor": "floor", "Ceiling": "ceil"}
_CHAR_TESTS = {"IsDigit", "IsLetter", "IsLetterOrDigit", "IsWhiteSpace", "IsUpper", "IsLower", "IsPunctuation",
               "IsSeparator", "IsSymbol", "IsControl", "IsNumber"}
_FORMAT = re.compile(r"([FfNnEeDdXxPpGgRr])(\d{0,2})")
_MIDPOINT = {"ToEven": "even", "AwayFromZero": "away", "ToZero": "zero", "ToNegativeInfinity": "floor",
             "ToPositiveInfinity": "ceiling"}
APPROX_CODE = "FLOAT_PRECISION_DIFFERENCE"
CULTURE_CODE = "CULTURE_SENSITIVE_COMPARISON"


def cs_exception(name: str) -> str | None:
    """`System.X` for an exception of .NET the subset knows, written `X` or `System.X`."""
    simple = name.removeprefix("System.")
    return f"System.{simple}" if simple in CS_EXCEPTIONS else None


class CsLowerer(Lowerer):
    language = "csharp"

    def __init__(self, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
        super().__init__(*args, **kwargs)
        self.catches: list[str] = []  # names of the exceptions being handled (for `throw;`)
        self.counter = 0
        self.local_consts: dict[str, int] = {}  # values of the local constants in scope (const int K = 3)

    # -- helpers --------------------------------------------------------------------------
    def loc(self, at: N | None) -> SourceLocation | None:
        if at is None:
            return None
        start = SourcePosition(max(1, at.line), max(1, at.col))
        return SourceLocation(self.path, start, SourcePosition(start.line, start.column + 1), "csharp")

    def warn(self, code: str, message: str, at: N | None) -> None:
        if not any(d.code == code and d.message == message for d in self.diagnostics):
            self.diagnostics.append(Diagnostic(code, message, DiagnosticSeverity.WARNING, "csharp", self.loc(at)))

    def fresh(self, prefix: str) -> str:
        self.counter += 1
        return f"{prefix}__{self.counter}"

    def primary(self, infos: list[ClassInfo]) -> ClassInfo | None:
        """The class that gives the Java file its name: the one with Main, else the one named as the file, else the first."""
        stem = posixpath.splitext(posixpath.basename(self.path))[0]
        for info in infos:
            if any(m.static for m in info.methods.get("Main", [])):
                return info
        for info in infos:
            if info.name == stem:
                return info
        return infos[0] if infos else None

    def module(self) -> IRModule:
        module = super().module()
        return replace(module, provenance=ProvenanceMetadata("csharp", "csharp-subset", ADAPTER_VERSION, PARSER_LABEL))

    def check_import(self, item: N) -> None:  # C# has no imports; usings are checked by the front end
        return

    # -- types -----------------------------------------------------------------------------
    def reference_type(self, ref: TypeRef, at: N | None) -> JT:
        name = ref.name
        simple = name.removeprefix("System.Collections.Generic.").removeprefix("System.Text.").removeprefix("System.")
        if simple == "String":
            return STRING
        if simple == "StringBuilder":
            if ref.args:
                self.refuse("PARSE_ERROR", "StringBuilder n'a pas d'arguments de type.", at)
            return BUILDER
        if simple == "List":
            if len(ref.args) != 1:
                self.refuse("GENERICS_UNSUPPORTED", "List demande un argument de type (List<int>...).", at)
            arg = ref.args[0]
            if arg.dims:
                self.refuse("COLLECTION_UNSUPPORTED", "Les listes de tableaux ne sont pas prises en charge.", at)
            if arg.name in BOXES:
                elem: JT = BOXES[arg.name]
                if elem == BYTE:
                    self.refuse("COLLECTION_UNSUPPORTED", "Les listes de sbyte ne sont pas prises en charge.", at)
            else:
                elem = self.reference_type(arg, at)
                if elem.kind == "list":
                    self.refuse("COLLECTION_UNSUPPORTED", "Les listes de listes ne sont pas encore prises en charge.", at)
                if elem == BUILDER:
                    self.refuse("COLLECTION_UNSUPPORTED", "Les listes de StringBuilder ne sont pas prises en charge.", at)
            return JT("list", elem=elem)
        if simple in _REFUSED_TYPES:
            code, message = _REFUSED_TYPES[simple]
            self.refuse(code, message, at)
        if ref.args:
            self.refuse("GENERICS_UNSUPPORTED", f"Type générique non pris en charge : {name}.", at)
        found = self.project.lookup(name, self.ctx)
        if found is not None:
            self.check_access(found, at)
            return JT("cls", found.fqcn)
        exc = cs_exception(name)
        if exc is not None:
            return JT("cls", exc)
        if simple in _REFUSED_EXCEPTIONS:
            self.refuse("EXCEPTION_UNSUPPORTED", _REFUSED_EXCEPTIONS[simple], at)
        self.refuse("TYPE_UNSUPPORTED", f"Type inconnu ou non pris en charge : {name}.", at)

    def exception_base(self, ref: TypeRef, at: N) -> str | None:
        if self.project.lookup(ref.name, self.ctx) is not None:
            return None
        exc = cs_exception(ref.name)
        if exc is not None:
            return exc
        simple = ref.name.removeprefix("System.")
        if simple in _REFUSED_EXCEPTIONS:
            raise Refused("INHERITANCE_UNSUPPORTED", _REFUSED_EXCEPTIONS[simple], at)
        return None

    def check_access(self, found: ClassInfo, at: N | None) -> None:
        """A class of another namespace is a Java class of another package: only the primary class of its file is public."""
        if found.package == "" and self.ctx.package:
            self.refuse("CLASS_ACCESS_UNSUPPORTED", f"La classe {found.name} est dans l'espace de noms global : Java ne "
                        "peut pas l'utiliser depuis un espace de noms (paquet).", at)
        if found.package != self.ctx.package and not found.public:
            self.refuse("CLASS_ACCESS_UNSUPPORTED", f"La classe {found.name} est utilisée depuis un autre espace de noms : "
                        "en Java, seule la classe principale d'un fichier (celle qui lui donne son nom) est publique ; "
                        f"placez {found.name} dans son propre fichier {found.name}.cs.", at)

    def is_throwable(self, t: JT) -> bool:
        if t.kind != "cls":
            return False
        if t.name.startswith("System."):
            return t.name.removeprefix("System.") in CS_EXCEPTIONS
        found = self.info(t)
        return found is not None and found.base is not None

    def is_library_exception(self, t: JT) -> bool:
        return t.kind == "cls" and t.name.startswith("System.")

    def printable(self, t: JT, at: N) -> None:
        """What .NET writes for a value Java writes differently is refused; objects print their ToString (the Java
        generator gives every class without one the ToString of .NET: its full name)."""
        if t.kind in ("array", "list"):
            self.refuse("COLLECTION_PRINT_UNSUPPORTED", "Afficher un tableau ou une liste écrit le nom de son type en .NET "
                        "(System.Int32[]) : utilisez string.Join.", at)
        if self.is_throwable(t):
            self.refuse("EXCEPTION_PRINT_UNSUPPORTED", "Afficher une exception écrit sa pile d'appels, qui diffère entre "
                        ".NET et Java : affichez e.Message.", at)

    # -- class members -----------------------------------------------------------------------
    def property_getter(self, info: ClassInfo | None, name: str) -> MethodInfo | None:
        if info is None:
            return None
        for m in info.methods.get("get" + name, []):
            if m.node.get("property") == name:
                return m
        return None

    def name(self, node: N) -> tuple[IRExpression, JT]:
        local = self.lookup_local(node.name)
        if local is None and self.find_field(self.cls, node.name) is None:
            getter = self.property_getter(self.cls, node.name)
            if getter is not None:
                call = N("call", node, target=None, name=getter.name, args=[])
                return self.user_call(self.cls, None, call, implicit=True)
        return super().name(node)

    def class_named(self, node: N) -> ClassInfo | str | None:
        """A project class, an owner of library statics (int, Math, Console...), or None."""
        if node.kind == "field":
            dotted = _dotted(node)
            if dotted is None or self.lookup_local(dotted.split(".")[0]) is not None or \
                    self.find_field(self.cls, dotted.split(".")[0]) is not None:
                return None
            if dotted in self.project.classes:
                return self.project.classes[dotted]
            for prefix in ("System.Collections.Generic.", "System.Text.", "System."):
                if dotted.startswith(prefix):
                    rest = dotted.removeprefix(prefix)
                    if "." not in rest:
                        return self.library_owner(rest, node)
            return None
        if node.kind != "name" or self.lookup_local(node.name) is not None or self.find_field(self.cls, node.name) is not None:
            return None
        if self.property_getter(self.cls, node.name) is not None:
            return None
        found = self.project.lookup(node.name, self.ctx)
        if found is not None:
            self.check_access(found, node)
            return found
        return self.library_owner(node.name, node)

    def function(self, m: MethodInfo):  # type: ignore[no-untyped-def]
        if m.name == "Main":
            if not m.static:
                self.refuse("PARSE_ERROR", "Main est une méthode static.", m.node)
            if m.params and (len(m.params) != 1 or m.params[0][1] != JT("array", elem=STRING)) or m.ret not in (VOID, INT):
                self.refuse("UNSUPPORTED_CONSTRUCT", "Main s'écrit static void Main(), static void Main(string[] args) "
                            "ou static int Main(...).", m.node)
        return super().function(m)

    def library_owner(self, name: str, node: N) -> str | None:
        if name in _VALUE_OWNERS:
            return _VALUE_OWNERS[name]
        if name in _LIBRARY or name in CS_EXCEPTIONS or name in _REFUSED_TYPES:
            return name
        return None

    def field_access(self, node: N) -> tuple[IRExpression, JT]:
        loc = self.loc(node)
        owner = self.class_named(node.target)
        if isinstance(owner, ClassInfo):
            getter = self.property_getter(owner, node.name)
            if getter is not None and node.name not in owner.fields:
                return self.user_call(owner, None, N("call", node, target=None, name=getter.name, args=[]), static_only=True)
            return super().field_access(node)
        if isinstance(owner, str):
            key = (owner, node.name)
            if key in _CONSTANTS:
                code, t = _CONSTANTS[key]
                return IRExpression(_id("mem"), "member", raw=node.name, operator="const", callee=code, value_type=ir_type(t),
                                    location=loc), t
            if owner == "string" and node.name == "Empty":
                return self.literal("", "string", STRING, node), STRING
            if owner == "Environment" and node.name == "NewLine":
                return self.literal("\n", "string", STRING, node), STRING
            if owner in _REFUSED_TYPES:
                code, message = _REFUSED_TYPES[owner]
                self.refuse(code, message, node)
            if owner in _LIBRARY_REFUSED:
                code, message = _LIBRARY_REFUSED[owner]
                self.refuse(code, message, node)
            if owner == "Environment":
                self.refuse("NONDETERMINISTIC_UNSUPPORTED", f"Environment.{node.name} dépend de la machine.", node)
            if owner == "Console":
                self.refuse("API_UNSUPPORTED", f"Console.{node.name} n'est pas pris en charge.", node)
            self.refuse("API_UNSUPPORTED", f"{owner}.{node.name} n'est pas pris en charge.", node)
        if node.target.kind == "call" and node.target.name == "GetType" and not node.target.args and \
                node.target.target is not None and node.name in ("Name", "FullName"):
            receiver, rt = self.expr(node.target.target)
            if not self.is_throwable(rt):
                self.refuse("REFLECTION_UNSUPPORTED", "GetType() n'est pris en charge que sur une exception.", node)
            return self.api("cs.typeName" if node.name == "Name" else "cs.fullTypeName", [receiver], STRING, node)
        target, tt = self.expr(node.target)
        name = node.name
        if tt.kind == "array" and name == "Length":
            return IRExpression(_id("mem"), "member", raw="length", operator="length", operands=(target,), value_type=ir_type(INT),
                                location=loc), INT
        if tt == STRING and name == "Length":
            return self.api("string.length", [target], INT, node)
        if tt == BUILDER and name == "Length":
            return self.api("sb.length", [target], INT, node)
        if tt.kind == "list" and name == "Count":
            return self.api("list.size", [target], INT, node)
        if self.is_throwable(tt) and name == "Message":
            return self.api("cs.message", [target], STRING, node)
        if self.is_throwable(tt) and name in ("StackTrace", "InnerException", "Source", "Data", "HResult", "TargetSite"):
            self.refuse("API_UNSUPPORTED", f"Exception.{name} n'est pas pris en charge.", node)
        found = self.info(tt)
        if found is not None:
            getter = self.property_getter(found, name)
            if getter is not None and name not in found.fields:
                return self.user_call(found, target, N("call", node, target=None, name=getter.name, args=[]))
            return super().field_access(node)
        if tt.kind == "array" and name in ("Rank", "LongLength"):
            self.refuse("API_UNSUPPORTED", f"Array.{name} n'est pas pris en charge.", node)
        if tt.kind == "list" and name == "Capacity":
            self.refuse("API_UNSUPPORTED", "List.Capacity n'est pas pris en charge.", node)
        self.refuse("UNKNOWN_NAME", f"Membre inconnu : {name} (sur {tt}).", node)

    # -- statements ---------------------------------------------------------------------------
    def statement(self, node: N) -> list[IRStatement]:
        if node.kind == "rethrow":
            if not self.catches:
                self.refuse("PARSE_ERROR", "throw; ne s'écrit que dans un catch.", node)
            name = self.catches[-1]
            local = self.lookup_local(name)
            assert local is not None
            loc = self.loc(node)
            value = self.identifier(name, local.type, node)
            return [IRStatement(_id("stmt"), "exception", exception_stmt=IRException(_id("exc"), "raise", ir_type(local.type),
                                message_expr=value, location=loc), operator="rethrow", location=loc)]
        if node.kind == "return" and node.value is not None and node.value.kind == "new" and node.value.type is None:
            node.value.__dict__["type"] = self.declared_type(self.ret, node)
        return super().statement(node)

    def declared_type(self, t: JT, at: N) -> TypeRef:
        """The written type of `t`, for `new()` whose type is the one expected."""
        if t.kind == "cls":
            return TypeRef(t.name, (), 0, at)  # type: ignore[arg-type]
        if t == BUILDER:
            return TypeRef("StringBuilder", (), 0, at)  # type: ignore[arg-type]
        if t.kind == "list" and t.elem is not None:
            elem = t.elem
            arg = {v: k for k, v in BOXES.items()}.get(elem) if elem.kind == "prim" else None
            name = arg or ("String" if elem == STRING else elem.name)
            return TypeRef("List", (TypeRef(name, (), 0, at),), 0, at)  # type: ignore[arg-type]
        self.refuse("PARSE_ERROR", f"new() ne crée pas un {t}.", at)

    def local(self, node: N) -> IRStatement:
        if node.type.name == "var" and node.init is not None and node.init.kind == "array_init" and node.init.get("implicit"):
            e, t = self.expr(node.init)
            self.declare_local(node.name, t, node.final, node)
            mutable = not node.final and node.name in self.assigned
            return self.declaration(node.name, t, e, mutable, node)
        if node.type.name != "var" and node.init is not None and node.init.kind == "new" and node.init.type is None:
            node.init.__dict__["type"] = node.type
        value = _cs_constant(node.init, self) if node.get("const") else None
        statement = super().local(node)
        if isinstance(value, int):
            self.local_consts[node.name] = value
        else:
            self.local_consts.pop(node.name, None)
        return statement

    def initializer(self, init: N, t: JT) -> IRExpression:
        if init.kind == "new" and init.type is None:
            init.__dict__["type"] = self.declared_type(t, init)
        if init.kind == "array_init" and init.get("implicit"):
            e, et = self.expr(init)
            return self.assign_convert(e, et, t, init)
        return super().initializer(init, t)

    def foreach(self, node: N, label: str | None) -> IRStatement:
        """foreach over a string reads its characters; a list must not change while it is read (.NET raises an
        InvalidOperationException at the next step, which Java does not always do)."""
        iterable = node.iterable
        _, it = self.expr(iterable)
        if it == STRING:
            iterable = N("call", iterable, target=iterable, name="ToCharArray", args=[])
            node = N("foreach", node, name=node.name, type=node.type, iterable=iterable, final=True, body=node.body)
        elif it.kind == "list":
            self.check_list_loop(node)
        if node.type.name != "var":
            t = self.resolve(node.type, node)
            elem = JT("array", elem=CHAR).elem if it == STRING else it.elem
            if elem is not None and t != elem:
                self.refuse("FOREACH_CONVERSION_UNSUPPORTED", f"La variable de la boucle ({t}) n'a pas le type des éléments "
                            f"({elem}).", node)
        if node.name in self.assigned:
            self.refuse("PARSE_ERROR", f"La variable d'itération '{node.name}' ne peut pas être modifiée.", node)
        return super().foreach(node, label)

    def check_list_loop(self, node: N) -> None:
        target = node.iterable
        changes = {"Add", "AddRange", "Insert", "InsertRange", "Remove", "RemoveAt", "RemoveAll", "RemoveRange", "Clear",
                   "Sort", "Reverse"}
        name = target.name if target.kind == "name" else None
        local = self.lookup_local(name) if name else None

        def walk(item: object) -> None:
            if isinstance(item, list):
                for x in item:
                    walk(x)
                return
            if not isinstance(item, N):
                return
            if item.kind == "call" and item.target is not None and _same(item.target, target) and item.name in changes:
                self.refuse("LIST_MODIFIED_IN_FOREACH", f"La liste parcourue est modifiée ({item.name}) dans la boucle : "
                            ".NET lève une InvalidOperationException, Java pas toujours.", item)
            if item.kind == "assign" and item.target.kind == "index" and _same(item.target.target, target):
                self.refuse("LIST_MODIFIED_IN_FOREACH", "Un élément de la liste parcourue est modifié dans la boucle : .NET "
                            "lève une InvalidOperationException, Java non.", item)
            if item.kind in ("call", "new") and any(_same(a, target) for a in item.args):
                self.refuse("LIST_MODIFIED_IN_FOREACH", "La liste parcourue est passée à une méthode dans la boucle : elle "
                            "pourrait y être modifiée (.NET lève alors une InvalidOperationException, Java pas toujours).", item)
            if local is None and item.kind == "call" and (item.target is None or item.target.kind in ("name", "this")) \
                    and self.calls_user(item):
                self.refuse("LIST_MODIFIED_IN_FOREACH", "Une méthode est appelée dans une boucle sur une liste qui n'est pas "
                            "une variable locale : elle pourrait la modifier (.NET lève alors une "
                            "InvalidOperationException, Java pas toujours).", item)
            for value in item.__dict__.values():
                if isinstance(value, (N, list)):
                    walk(value)

        walk(node.body)

    def calls_user(self, call: N) -> bool:
        if call.target is None:
            return self.cls is not None and call.name in self.cls.methods
        owner = self.class_named(call.target) if call.target.kind == "name" else None
        return isinstance(owner, ClassInfo) or call.target.kind == "this" or \
            call.target.kind == "name" and self.lookup_local(call.target.name) is not None and \
            self.lookup_local(call.target.name).type.kind == "cls"  # type: ignore[union-attr]

    def switch_statement(self, node: N) -> IRStatement:
        st = self.expr(node.subject)[1]
        if st in (LONG, BOOLEAN, DOUBLE, FLOAT):
            self.refuse("SWITCH_UNSUPPORTED", f"switch sur un {st} n'est pas pris en charge (int, char, string).", node.subject)
        return super().switch_statement(node)

    def try_statement(self, node: N) -> IRStatement:
        """Each catch names its exception (a fresh name when C# writes none): `throw;` rethrows it."""
        named = []
        for catch in node.catches:
            if len(catch.types) != 1:
                self.refuse("PARSE_ERROR", "Un catch porte sur un type.", catch)
            t = self.resolve(catch.types[0], catch)
            if not self.is_throwable(t):
                self.refuse("TYPE_ERROR", f"catch demande une exception (trouvé {t}).", catch)
            name = catch.name or self.fresh("ex")
            named.append(N("catch", catch, types=catch.types, name=name, body=_RethrowScope(catch.body, name)))
        return super().try_statement(N("try", node, body=node.body, catches=named, final=node.final))

    def block_items(self, items: list[N]) -> list[IRStatement]:
        if isinstance(items, _RethrowItems):
            self.catches.append(items.name)
            try:
                return super().block_items(list(items))
            finally:
                self.catches.pop()
        return super().block_items(items)

    # -- assignments ------------------------------------------------------------------------
    def assignment(self, node: N) -> IRStatement:
        target = node.target
        while target.kind == "paren":
            target = target.inner
        loc = self.loc(node)
        if target.kind == "index":
            collection, ct = self.expr(target.target)
            if ct.kind == "list" or ct == BUILDER:
                index, it = self.expr(target.index)
                index = self.index_value(index, it, target.index)
                elem = ct.elem if ct.kind == "list" else CHAR
                assert elem is not None
                if node.op == "=":
                    e, et = self.expr(node.value)
                    value = self.assign_convert(e, et, elem, node.value)
                else:
                    if _has_side_effect(target.target) or _has_side_effect(target.index):
                        self.refuse("COMPOUND_SIDE_EFFECT_UNSUPPORTED", f"'{node.op}' sur un élément dont la liste ou l'indice "
                                    "a un effet (appel, ++).", target)
                    element, _ = self.api("cs.listGet" if ct.kind == "list" else "sb.charAt", [collection, index], elem, target)
                    value = self.combine(node.op[:-1], element, node.value, elem, node)
                callee = "cs.listSet" if ct.kind == "list" else "cs.sbSet"
                call, _ = self.api(callee, [collection, index, value], VOID, node)
                return IRStatement(_id("stmt"), "expression", expression=call, location=loc)
            if ct == STRING:
                self.refuse("PARSE_ERROR", "Une chaîne ne se modifie pas : s[i] est en lecture seule.", target)
        if target.kind == "field" and target.name == "Length" and self.class_named(target.target) is None:
            receiver, rt = self.expr(target.target)
            if rt == BUILDER:
                if node.op != "=":
                    self.refuse("API_UNSUPPORTED", f"sb.Length {node.op} n'est pas pris en charge : écrivez sb.Length = ....", node)
                e, et = self.expr(node.value)
                call, _ = self.api("cs.sbSetLength", [receiver, self.convert_to((e, et), INT, node.value)], VOID, node)
                return IRStatement(_id("stmt"), "expression", expression=call, location=loc)
        if node.op in ("/=", "%=") and target.kind in ("name", "field", "index"):
            tt = self.expr(target)[1]
            if is_integral(tt):
                current, _ = self.lvalue(target)
                if _has_side_effect(target):
                    self.refuse("COMPOUND_SIDE_EFFECT_UNSUPPORTED", f"'{node.op}' sur une cible qui a un effet (appel, ++).", target)
                value = self.combine(node.op[:-1], current, node.value, tt, node)
                return IRStatement(_id("stmt"), "assignment", target=current, expression=value, operator="=", location=loc)
        if node.op == "+=" and target.kind in ("name", "field", "index") and is_string(self.expr(target)[1]):
            current, _ = self.lvalue(target)
            e, et = self.expr(node.value)
            self.printable(et, node.value)
            value = self.text_of(e, et, node.value)
            return IRStatement(_id("stmt"), "assignment", target=current, expression=value, operator="+=", location=loc)
        return super().assignment(node)

    def combine(self, op: str, current: IRExpression, value_node: N, t: JT, node: N) -> IRExpression:
        """`current op value`, converted back to `t` (a compound assignment)."""
        e, et = self.expr(value_node)
        result_t, left, right = self.binary_operands(op, current, t, e, et, node)
        combined = self.arith(op, left, right, result_t, node, value_node)
        return self.cast(combined, result_t, t, node)

    def lvalue(self, node: N) -> tuple[IRExpression, JT]:
        if node.kind == "field" and self.class_named(node.target) is None:
            _, tt = self.expr(node.target)
            found = self.info(tt)
            if found is not None and self.property_getter(found, node.name) is not None and node.name not in found.fields:
                self.refuse("PARSE_ERROR", f"La propriété {node.name} est en lecture seule.", node)
            if tt in (STRING, BUILDER) or tt.kind in ("list", "array"):
                self.refuse("PARSE_ERROR", f"{node.name} est en lecture seule.", node)
        if node.kind == "name" and self.lookup_local(node.name) is None and self.find_field(self.cls, node.name) is None and \
                self.property_getter(self.cls, node.name) is not None:
            self.refuse("PARSE_ERROR", f"La propriété {node.name} est en lecture seule.", node)
        return super().lvalue(node)

    # -- expressions ---------------------------------------------------------------------------
    def expr(self, node: N) -> tuple[IRExpression, JT]:
        kind = node.kind
        if kind == "index":
            target, tt = self.expr(node.target)
            if tt.kind == "list" or tt in (STRING, BUILDER):
                index, it = self.expr(node.index)
                index = self.index_value(index, it, node.index)
                if tt == STRING:
                    return self.api("string.charAt", [target, index], CHAR, node)
                if tt == BUILDER:
                    return self.api("sb.charAt", [target, index], CHAR, node)
                assert tt.elem is not None
                return self.api("cs.listGet", [target, index], tt.elem, node)
            if tt.kind != "array":
                self.refuse("TYPE_ERROR", f"[] ne s'applique pas à un {tt}.", node)
        if kind == "interp":
            return self.interpolation(node)
        if kind == "array_init" and node.get("implicit") and node.type is None:
            return self.implicit_array(node)
        if kind == "new" and node.type is None:
            self.refuse("PARSE_ERROR", "new() n'est pris en charge que là où le type attendu est écrit (déclaration, "
                        "affectation d'un champ ou return).", node)
        return super().expr(node)

    def implicit_array(self, node: N) -> tuple[IRExpression, JT]:
        """`new[] { 1, 2.5 }`: an array of the best common type of its elements."""
        if not node.items:
            self.refuse("PARSE_ERROR", "new[] { } sans élément : le type est inconnu.", node)
        if any(item.kind == "array_init" and not item.get("implicit") for item in node.items):
            self.refuse("PARSE_ERROR", "new[] { { ... } } : écrivez new[] { new[] { ... } }.", node)
        typed = [self.expr(item) for item in node.items]
        elem = typed[0][1]
        for _, t in typed[1:]:
            if t == elem:
                continue
            if is_numeric(t) and is_numeric(elem) and t != CHAR and elem != CHAR:
                elem = t if widens(elem, t) else elem if widens(t, elem) else None  # type: ignore[assignment]
                if elem is None:
                    break
            else:
                elem = None  # type: ignore[assignment]
                break
        if elem is None or elem.kind == "void":
            self.refuse("TYPE_ERROR", "Les éléments de new[] { ... } n'ont pas de type commun.", node)
        t = JT("array", elem=elem)
        items = [self.assign_convert(e, et, elem, item) for (e, et), item in zip(typed, node.items, strict=True)]
        return IRExpression(_id("array"), "array", operator="init", operands=tuple(items), value_type=ir_type(t),
                            location=self.loc(node)), t

    def binary(self, node: N) -> tuple[IRExpression, JT]:
        op = node.op
        if op in ("==", "!="):
            left, lt = self.expr(node.left)
            right, rt = self.expr(node.right)
            if is_string(lt) and is_string(rt):
                e, _ = self.api("string.equals", [left, right], BOOLEAN, node)
                if op == "!=":
                    e = IRExpression(_id("un"), "unary", operator="!", operands=(e,), value_type=ir_type(BOOLEAN), location=self.loc(node))
                return e, BOOLEAN
            if lt == BUILDER or rt == BUILDER:
                self.refuse("IDENTITY_UNSUPPORTED", "== entre StringBuilder compare leurs références.", node)
        if op in ("+", "-", "*", "/", "%"):
            self.check_constant(node)
        if op in ("/", "%"):
            left, lt = self.expr(node.left)
            right, rt = self.expr(node.right)
            result, left, right = self.binary_operands(op, left, lt, right, rt, node)
            return self.arith(op, left, right, result, node, node.right, node.left), result
        return super().binary(node)

    def check_constant(self, node: N) -> None:
        """C# evaluates an integer expression of constants when it compiles, and refuses one that overflows."""
        a, b = _cs_constant(node.left, self), _cs_constant(node.right, self)
        if not isinstance(a, int) or not isinstance(b, int):
            return
        if node.op in ("/", "%") and b == 0:
            self.refuse("PARSE_ERROR", "Division entière par la constante zéro : C# refuse de compiler ce programme (CS0020).", node)
        if node.op == "+":
            value = a + b
        elif node.op == "-":
            value = a - b
        elif node.op == "*":
            value = a * b
        else:
            value = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1) if node.op == "/" else 0
        wide = _constant_long(node.left) or _constant_long(node.right) or not -2**31 <= a < 2**31 or not -2**31 <= b < 2**31
        low, high = (-2**63, 2**63) if wide else (-2**31, 2**31)
        if not low <= value < high:
            self.refuse("PARSE_ERROR", "Cette opération sur des constantes dépasse la capacité de son type : C# refuse de "
                        "compiler ce programme (CS0220).", node)

    def arith(self, op: str, left: IRExpression, right: IRExpression, t: JT, node: N, right_node: N,
              left_node: N | None = None) -> IRExpression:
        """`left op right` in type `t`; an integer division whose operands may be (MinValue, -1) is `cs.div` or `cs.rem`."""
        if op in ("/", "%") and t in (INT, LONG):
            divisor = _cs_constant(right_node, self)
            dividend = _cs_constant(left_node, self) if left_node is not None else None
            minimum = -2**31 if t == INT else -2**63
            safe = isinstance(divisor, int) and divisor not in (-1, 0) or isinstance(dividend, int) and dividend != minimum
            if not safe:
                return IRExpression(_id("call"), "call", operator="api", callee="cs.div" if op == "/" else "cs.rem",
                                    operands=(left, right), value_type=ir_type(t), location=self.loc(node))
        return IRExpression(_id("bin"), "binary", operator=op, operands=(left, right), value_type=ir_type(t), location=self.loc(node))

    def concat(self, pieces: list[N], node: N) -> tuple[IRExpression, JT]:
        parts: list[IRExpression] = []
        for piece in pieces:
            e, t = self.expr(piece)
            self.printable(t, piece)
            parts.append(self.text_of(e, t, piece))
        return IRExpression(_id("cat"), "call", operator="concat", operands=tuple(parts), value_type=ir_type(STRING),
                            location=self.loc(node)), STRING

    def text_of(self, e: IRExpression, t: JT, at: N) -> IRExpression:
        """The text .NET writes for a value: `cs.str` for the values Java writes differently (double, float, bool)."""
        if t in (DOUBLE, FLOAT, BOOLEAN):
            return IRExpression(_id("call"), "call", operator="api", callee="cs.str", operands=(e,), value_type=ir_type(STRING),
                                location=self.loc(at))
        return e

    def cast_expr(self, node: N) -> tuple[IRExpression, JT]:
        target = self.resolve(node.type, node)
        if target.kind != "prim":
            e, t = self.expr(node.operand)
            if t == target:
                return e, t
            self.refuse("CAST_UNSUPPORTED", f"Le cast vers {target} n'est pas pris en charge.", node)
        return super().cast_expr(node)

    def assign_convert(self, e: IRExpression, source: JT, target: JT, at: N, invocation: bool = False) -> IRExpression:
        if source.kind == "cls" and target.kind == "cls" and source != target and self.is_subclass(source, target):
            return e
        if target.kind == "prim" and target.name in ("byte", "short") and source in (INT, CHAR) and not invocation:
            value = _cs_constant(at, self)
            low, high = (-128, 127) if target == BYTE else (-32768, 32767)
            if isinstance(value, int) and low <= value <= high and source == INT:
                return self.cast(e, source, target, at)
            self.refuse("TYPE_ERROR", f"Conversion de {source} vers {target} impossible sans cast explicite.", at)
        if target == CHAR and source.kind == "prim" and source != CHAR:
            self.refuse("TYPE_ERROR", f"Conversion de {source} vers char impossible sans cast explicite.", at)
        if source == CHAR and target in (SHORT, BYTE):
            self.refuse("TYPE_ERROR", f"Conversion de char vers {target} impossible sans cast explicite.", at)
        return super().assign_convert(e, source, target, at, invocation)

    def is_subclass(self, source: JT, target: JT) -> bool:
        current: str | None = source.name
        while current is not None:
            if current == target.name:
                return True
            if current.startswith("System."):
                parent = CS_EXCEPTIONS.get(current.removeprefix("System."))
                current = f"System.{parent}" if parent else None
            else:
                found = self.project.classes.get(current)
                current = found.base if found is not None else None
        return False

    def lower_literal(self, node: N, negative: bool) -> tuple[IRExpression, JT]:
        if node.type in ("int", "long"):  # decimal digits, the range checked by the lexer
            value = int(node.value)
            if negative:
                value = -value
            t = INT if node.type == "int" else LONG
            if node.type == "int" and value == 2**31:
                self.refuse("PARSE_ERROR", f"Littéral entier trop grand pour un int : {node.value}.", node)
            return self.literal(str(value), node.type, t, node), t
        return super().lower_literal(node, negative)

    def ternary(self, node: N) -> tuple[IRExpression, JT]:
        for branch in (node.then, node.other):
            if branch.kind == "new" and branch.type is None:
                self.refuse("PARSE_ERROR", "new() dans une branche de ?: n'est pas pris en charge : écrivez le type.", branch)
        return super().ternary(node)

    def new(self, node: N) -> tuple[IRExpression, JT]:
        loc = self.loc(node)
        name = node.type.name
        simple = name.removeprefix("System.Collections.Generic.").removeprefix("System.Text.").removeprefix("System.")
        if simple == "List":
            t = self.reference_type(node.type, node)
            assert t.elem is not None
            if node.items is not None:
                if node.args:
                    self.refuse("API_UNSUPPORTED", "new List<T>(...) { ... } : la capacité ou la copie avec un initialiseur "
                                "n'est pas prise en charge.", node)
                items = []
                for item in node.items:
                    e, et = self.expr(item)
                    items.append(self.assign_convert(e, et, t.elem, item))
                return self.api("cs.listOf", items, t, node)
            if not node.args:
                return self.api("list.new", [], t, node)
            if len(node.args) != 1:
                self.refuse("API_UNSUPPORTED", "new List<T> prend au plus un argument.", node)
            e, et = self.expr(node.args[0])
            if et == t:
                return self.api("list.new", [e], t, node)
            if et.kind == "array" and et.elem == t.elem:
                return self.api("cs.listFromArray", [e], t, node)
            if is_integral(et):
                value = _cs_constant(node.args[0], self)
                if not isinstance(value, int) or value < 0:
                    self.refuse("API_UNSUPPORTED", "new List<T>(capacité) est pris en charge avec une capacité constante "
                                "positive.", node)
                return self.api("list.new", [], t, node)
            self.refuse("TYPE_ERROR", f"new {t} depuis un {et}.", node)
        if node.items is not None:
            self.refuse("OBJECT_INITIALIZER_UNSUPPORTED", "Un initialiseur { ... } n'est pris en charge que pour List<T>.", node)
        if simple == "StringBuilder":
            if node.type.args:
                self.refuse("PARSE_ERROR", "StringBuilder n'a pas d'arguments de type.", node)
            if len(node.args) > 1:
                self.refuse("API_UNSUPPORTED", "new StringBuilder prend au plus un argument.", node)
            operands = []
            if node.args:
                e, et = self.expr(node.args[0])
                if et != STRING:
                    value = _cs_constant(node.args[0], self)
                    if not (is_integral(et) and isinstance(value, int) and value >= 0):
                        self.refuse("API_UNSUPPORTED", "new StringBuilder(n) est pris en charge avec une capacité constante "
                                    "positive, ou new StringBuilder(chaine).", node)
                else:
                    operands.append(e)
            return self.api("sb.new", operands, BUILDER, node)
        if simple == "String":
            typed = self.typed_args(node)
            if len(typed) == 1 and typed[0][1] == JT("array", elem=CHAR):
                return self.api("string.fromChars", [typed[0][0]], STRING, node)
            if len(typed) == 2 and typed[0][1] == CHAR:
                return self.api("cs.repeatChar", [typed[0][0], self.convert_to(typed[1], INT, node)], STRING, node)
            self.refuse("API_UNSUPPORTED", "new string(...) n'est pris en charge que depuis un char[] ou (char, nombre).", node)
        exc = cs_exception(name) if self.project.lookup(name, self.ctx) is None else None
        if exc is not None:
            typed = self.typed_args(node)
            if len(typed) > 1 or typed and typed[0][1] != STRING:
                if exc == "System.ArgumentException" and len(typed) == 2 and all(t == STRING for _, t in typed):
                    return IRExpression(_id("new"), "call", operator="new", callee=exc, operands=tuple(e for e, _ in typed),
                                        value_type=ir_type(JT("cls", exc)), location=loc), JT("cls", exc)
                if exc == "System.ArgumentOutOfRangeException" and len(typed) == 2 and all(t == STRING for _, t in typed):
                    return IRExpression(_id("new"), "call", operator="new", callee=exc, operands=tuple(e for e, _ in typed),
                                        value_type=ir_type(JT("cls", exc)), location=loc), JT("cls", exc)
                self.refuse("API_UNSUPPORTED", f"new {simple}(...) prend au plus un message (string) dans le sous-ensemble.", node)
            t = JT("cls", exc)
            return IRExpression(_id("new"), "call", operator="new", callee=exc, operands=tuple(e for e, _ in typed),
                                value_type=ir_type(t), location=loc), t
        if simple in _REFUSED_EXCEPTIONS and self.project.lookup(name, self.ctx) is None:
            self.refuse("EXCEPTION_UNSUPPORTED", _REFUSED_EXCEPTIONS[simple], node)
        if simple in _REFUSED_TYPES and self.project.lookup(name, self.ctx) is None:
            code, message = _REFUSED_TYPES[simple]
            self.refuse(code, message, node)
        found = self.project.lookup(name, self.ctx)
        if found is None:
            self.refuse("TYPE_UNSUPPORTED", f"Classe inconnue : {name}.", node)
        self.check_access(found, node)
        if "static" in found.node.notes:
            self.refuse("PARSE_ERROR", f"La classe static {found.name} ne s'instancie pas.", node)
        if node.type.args:
            self.refuse("GENERICS_UNSUPPORTED", f"new {name}<...> n'est pas pris en charge.", node)
        ctors = found.ctors or [MethodInfo("<init>", [], VOID, False, False, found.node, found.fqcn)]
        matching = [c for c in ctors if len(c.params) == len(node.args)]
        if not matching:
            self.refuse("PARSE_ERROR", f"Aucun constructeur de {found.name} à {len(node.args)} argument(s).", node)
        ctor = matching[0]
        if ctor.private and found is not self.cls:
            self.refuse("PARSE_ERROR", f"Le constructeur de {found.name} est privé.", node)
        operands = self.arguments(ctor.params, node.args, node)
        t = JT("cls", found.fqcn)
        return IRExpression(_id("new"), "call", operator="new", callee=found.fqcn, operands=tuple(operands), value_type=ir_type(t),
                            location=loc), t

    def new_array(self, node: N) -> tuple[IRExpression, JT]:
        if node.type.name == "String":
            self.refuse("NULL_UNSUPPORTED", "new string[n] crée un tableau rempli de null : utilisez un initialiseur { ... }.", node)
        return super().new_array(node)

    # -- formatted text -----------------------------------------------------------------------
    def interpolation(self, node: N) -> tuple[IRExpression, JT]:
        parts: list[IRExpression] = []
        for part in node.parts:
            if isinstance(part, str):
                if part:
                    parts.append(self.literal(part, "string", STRING, node))
                continue
            value_node, align_node, spec = part
            e, t = self.expr(value_node)
            align: int | None = None
            if align_node is not None:
                width = _cs_constant(align_node, self)
                if not isinstance(width, int):
                    self.refuse("FORMAT_UNSUPPORTED", "La largeur d'alignement est une constante entière.", align_node)
                align = width
            parts.append(self.formatted(e, t, align, spec, value_node))
        if not parts:
            parts.append(self.literal("", "string", STRING, node))
        if len(parts) == 1 and parts[0].value_type is not None and parts[0].value_type.name == "string":
            return parts[0], STRING
        return IRExpression(_id("cat"), "call", operator="concat", operands=tuple(parts), value_type=ir_type(STRING),
                            location=self.loc(node)), STRING

    def formatted(self, e: IRExpression, t: JT, align: int | None, spec: str | None, at: N) -> IRExpression:
        """One hole of a format: the value's text (with its format specifier), padded to `align`."""
        self.printable(t, at)
        if spec is not None and spec.strip() != spec:
            self.refuse("FORMAT_UNSUPPORTED", f"Format '{spec}' : les espaces n'y sont pas pris en charge.", at)
        if spec:
            text = self.format_spec(e, t, spec, at)
        else:
            text = self.text_of(e, t, at)
            if align and t != STRING and text is e:
                text = IRExpression(_id("call"), "call", operator="api", callee="cs.str", operands=(e,),
                                    value_type=ir_type(STRING), location=self.loc(at))
        if align:
            if abs(align) > 1000:
                self.refuse("FORMAT_UNSUPPORTED", "Largeur d'alignement trop grande.", at)
            width = self.literal(str(align), "int", INT, at)
            return IRExpression(_id("call"), "call", operator="api", callee="cs.align", operands=(text, width),
                                value_type=ir_type(STRING), location=self.loc(at))
        return text

    def format_spec(self, e: IRExpression, t: JT, spec: str, at: N) -> IRExpression:
        match = _FORMAT.fullmatch(spec)
        if match is None:
            self.refuse("FORMAT_UNSUPPORTED", f"Format '{spec}' non pris en charge (formats standard F, N, E, D, X, P, G "
                        "seulement ; les formats personnalisés comme 0.00 ne le sont pas).", at)
        letter, digits = match.group(1), match.group(2)
        upper = letter.upper()
        if not is_numeric(t) or t == CHAR:
            self.refuse("FORMAT_UNSUPPORTED", f"Format '{spec}' sur un {t} : les formats ne s'appliquent qu'aux nombres.", at)
        if upper in ("D", "X") and not is_integral(t):
            self.refuse("FORMAT_UNSUPPORTED", f"Le format {upper} ne s'applique qu'aux entiers.", at)
        if upper in ("G", "R"):
            if digits:
                self.refuse("FORMAT_UNSUPPORTED", f"Le format {spec} (chiffres significatifs) n'est pas pris en charge.", at)
            return self.text_of(e, t, at) if t in (DOUBLE, FLOAT) else IRExpression(
                _id("call"), "call", operator="api", callee="cs.str", operands=(e,), value_type=ir_type(STRING), location=self.loc(at))
        literal = self.literal(spec, "string", STRING, at)
        return IRExpression(_id("call"), "call", operator="api", callee="cs.format", operands=(e, literal), value_type=ir_type(STRING),
                            location=self.loc(at))

    def composite(self, node: N, args: list[N]) -> IRExpression:
        """`string.Format("{0} {1,5:F2}", a, b)` (a literal format): the concatenation of its pieces."""
        fmt = args[0]
        if fmt.kind != "literal" or fmt.type != "string":
            self.refuse("FORMAT_UNSUPPORTED", "Le format composite doit être une chaîne littérale.", fmt)
        values = [self.expr(a) for a in args[1:]]
        for (_, t), a in zip(values, args[1:], strict=True):
            if t.kind == "array":
                self.refuse("FORMAT_UNSUPPORTED", "Un tableau passé comme arguments d'un format n'est pas pris en charge.", a)
        pieces = _parse_composite(fmt.value)
        if pieces is None:
            self.refuse("FORMAT_UNSUPPORTED", "Format composite mal formé (accolades).", fmt)
        used = [p[0] for p in pieces if isinstance(p, tuple)]
        for index in used:
            if index >= len(values):
                self.refuse("FORMAT_UNSUPPORTED", f"Le format utilise l'argument {{{index}}}, qui n'existe pas (.NET lève une "
                            "FormatException).", fmt)
        effects = [_has_side_effect(a) for a in args[1:]]
        if any(effects) and (used != sorted(set(used)) or len(set(used)) != len(values)):
            self.refuse("FORMAT_UNSUPPORTED", "Un argument du format a un effet (appel...) et n'est pas utilisé une fois, "
                        "dans l'ordre : l'ordre d'évaluation changerait.", fmt)
        parts: list[IRExpression] = []
        for piece in pieces:
            if isinstance(piece, str):
                parts.append(self.literal(piece, "string", STRING, fmt))
                continue
            hole = cast("tuple[int, int | None, str | None]", piece)  # a hole of _parse_composite
            index, align, spec = hole
            e, t = values[index]
            parts.append(self.formatted(e, t, align, spec, args[1 + index]))
        if not parts:
            parts.append(self.literal("", "string", STRING, fmt))
        if len(parts) == 1 and parts[0].value_type is not None and parts[0].value_type.name == "string":
            return parts[0]
        return IRExpression(_id("cat"), "call", operator="concat", operands=tuple(parts), value_type=ir_type(STRING),
                            location=self.loc(node))

    # -- calls -------------------------------------------------------------------------------
    def call(self, node: N) -> tuple[IRExpression, JT]:
        target = node.target
        if target is not None and target.kind == "field" and target.name in ("Out", "Error") and \
                self.class_named(target.target) == "Console":
            if target.name == "Out":
                self.refuse("API_UNSUPPORTED", "Console.Out n'est pas pris en charge : Console.Write/WriteLine.", node)
            return self.console(node, error=True)
        if target is not None and target.kind == "call" and target.name == "GetType" and not target.args and \
                node.name in ("ToString",):
            self.refuse("REFLECTION_UNSUPPORTED", "GetType() n'est pris en charge que dans e.GetType().Name.", node)
        if target is None and self.cls is not None and node.name not in self.cls.methods:
            getter = self.property_getter(self.cls, node.name)
            if getter is not None:
                self.refuse("PARSE_ERROR", f"{node.name} est une propriété, pas une méthode.", node)
        return super().call(node)

    def user_call(self, info: ClassInfo | None, receiver: IRExpression | None, node: N, implicit: bool = False,
                  static_only: bool = False) -> tuple[IRExpression, JT]:
        if info is not None and node.name in info.methods and node.name.startswith("get") and \
                any(m.node.get("property") for m in info.methods[node.name]) and node.args:
            self.refuse("PARSE_ERROR", f"{node.name} est une propriété.", node)
        if info is not None and info.base is not None and node.name not in info.methods and receiver is not None:
            return self.library_method(receiver, JT("cls", info.fqcn), node)
        return super().user_call(info, receiver, node, implicit, static_only)

    def library_static(self, owner: str, node: N) -> tuple[IRExpression, JT]:
        name = node.name
        if owner in _REFUSED_TYPES:
            code, message = _REFUSED_TYPES[owner]
            self.refuse(code, message, node)
        if owner in _LIBRARY_REFUSED:
            code, message = _LIBRARY_REFUSED[owner]
            self.refuse(code, message, node)
        if owner == "Console":
            return self.console(node, error=False)
        if owner == "Math":
            return self.cs_math(node)
        if owner == "Convert":
            return self.convert(node)
        if owner == "Array":
            return self.array_static(node)
        if owner == "Environment":
            if name == "Exit":
                self.expect_args(node, 1)
                return self.api("cs.exit", [self.convert_to(self.expr(node.args[0]), INT, node.args[0])], VOID, node)
            self.refuse("NONDETERMINISTIC_UNSUPPORTED", f"Environment.{name} dépend de la machine.", node)
        if owner == "string":
            return self.string_static(node)
        if owner in _VALUE_TYPES:
            return self.value_static(owner, node)
        if owner in CS_EXCEPTIONS:
            self.refuse("API_UNSUPPORTED", f"{owner}.{name} n'est pas pris en charge.", node)
        self.refuse("API_UNSUPPORTED", f"{owner}.{name} n'est pas pris en charge.", node)

    def console(self, node: N, error: bool) -> tuple[IRExpression, JT]:
        name = node.name
        prefix = "print.e" if error else "print."
        if name in ("ReadLine", "Read", "ReadKey"):
            self.refuse("INPUT_UNSUPPORTED", "La lecture de l'entrée (Console.ReadLine) n'est pas prise en charge.", node)
        if name not in ("WriteLine", "Write"):
            self.refuse("API_UNSUPPORTED", f"Console.{name} n'est pas pris en charge.", node)
        java = "println" if name == "WriteLine" else "print"
        if not node.args:
            if name == "Write":
                self.refuse("API_UNSUPPORTED", "Console.Write() sans argument n'existe pas.", node)
            return self.api(prefix + java, [], VOID, node)
        if len(node.args) > 1:
            return self.api(prefix + java, [self.composite(node, node.args)], VOID, node)
        e, t = self.expr(node.args[0])
        if t == JT("array", elem=CHAR):
            e, t = self.api("string.fromChars", [e], STRING, node)
        self.printable(t, node.args[0])
        return self.api(prefix + java, [self.text_of(e, t, node.args[0])], VOID, node)

    def cs_math(self, node: N) -> tuple[IRExpression, JT]:
        name = node.name
        items = self.typed_args(node)
        for (_, t), arg in zip(items, node.args, strict=True):
            if not is_numeric(t) and not (name == "Round" and t.kind == "cls"):
                self.mode_or_refuse(arg, name)
        if name in _MATH_EXACT or name in _MATH_APPROX:
            self.expect_args(node, 1)
            if name in _MATH_APPROX:
                self.warn(APPROX_CODE, f"Math.{name} : Java et .NET (bibliothèque C) peuvent différer sur le dernier bit "
                          "du résultat.", node)
            java = _MATH_EXACT.get(name) or _MATH_APPROX[name]
            return self.api(f"math.{java}", [self.convert_to(items[0], DOUBLE, node)], DOUBLE, node)
        if name in ("Pow", "Atan2"):
            self.expect_args(node, 2)
            self.warn(APPROX_CODE, f"Math.{name} : Java et .NET (bibliothèque C) peuvent différer sur le dernier bit du "
                      "résultat.", node)
            return self.api(f"math.{name.lower()}", [self.convert_to(i, DOUBLE, node) for i in items], DOUBLE, node)
        if name == "Log":
            self.expect_args(node, (1, 2))
            self.warn(APPROX_CODE, "Math.Log : Java et .NET (bibliothèque C) peuvent différer sur le dernier bit du résultat.", node)
            if len(items) == 1:
                return self.api("math.log", [self.convert_to(items[0], DOUBLE, node)], DOUBLE, node)
            return self.api("cs.log", [self.convert_to(i, DOUBLE, node) for i in items], DOUBLE, node)
        if name == "Abs":
            self.expect_args(node, 1)
            t = items[0][1]
            if t in (SHORT, BYTE):
                self.refuse("API_UNSUPPORTED", f"Math.Abs sur un {t} n'est pas pris en charge (convertissez en int).", node)
            if t == CHAR:
                t = INT
            callee = "cs.abs" if t in (INT, LONG) else "math.abs"
            return self.api(callee, [self.convert_to(items[0], t, node)], t, node)
        if name in ("Max", "Min"):
            self.expect_args(node, 2)
            if items[0][1] != items[1][1] and (CHAR in (items[0][1], items[1][1])):
                self.refuse("API_UNSUPPORTED", f"Math.{name} entre char et nombre n'est pas pris en charge.", node)
            t = binary_promote(items[0][1], items[1][1]) if items[0][1] != items[1][1] else items[0][1]
            if t in (SHORT, BYTE, CHAR):
                self.refuse("API_UNSUPPORTED", f"Math.{name} sur des {t} n'est pas pris en charge (convertissez en int).", node)
            return self.api(f"math.{name.lower()}", [self.convert_to(i, t, node) for i in items], t, node)
        if name == "Round":
            return self.round(node, items)
        if name == "Truncate":
            self.expect_args(node, 1)
            return self.api("cs.truncate", [self.convert_to(items[0], DOUBLE, node)], DOUBLE, node)
        if name == "Sign":
            self.expect_args(node, 1)
            t = items[0][1]
            if t in (SHORT, BYTE, CHAR):
                t = INT
            if t == FLOAT:
                t = DOUBLE
            return self.api("cs.sign", [self.convert_to(items[0], t, node)], INT, node)
        if name in ("Cbrt", "Log2", "ILogB", "ScaleB", "FusedMultiplyAdd", "IEEERemainder", "BitIncrement", "BitDecrement",
                    "CopySign", "MaxMagnitude", "MinMagnitude", "ReciprocalEstimate", "ReciprocalSqrtEstimate", "Asinh",
                    "Acosh", "Atanh", "SinCos"):
            self.refuse("API_UNSUPPORTED", f"Math.{name} n'est pas pris en charge (son résultat diffère entre Java et .NET, "
                        "ou il n'a pas d'équivalent).", node)
        if name in ("Clamp", "DivRem", "BigMul"):
            self.refuse("API_UNSUPPORTED", f"Math.{name} n'est pas pris en charge.", node)
        self.refuse("API_UNSUPPORTED", f"Math.{name} n'est pas pris en charge.", node)

    def mode_or_refuse(self, arg: N, name: str) -> None:
        self.refuse("TYPE_ERROR", f"Math.{name} s'applique à des nombres.", arg)

    def round(self, node: N, items: list[tuple[IRExpression, JT]]) -> tuple[IRExpression, JT]:
        """Math.Round(x), Math.Round(x, n), Math.Round(x, mode), Math.Round(x, n, mode): as .NET computes them."""
        if not 1 <= len(node.args) <= 3:
            self.refuse("API_UNSUPPORTED", "Math.Round : 1 à 3 arguments.", node)
        if not is_numeric(items[0][1]):
            self.refuse("TYPE_ERROR", "Math.Round s'applique à un nombre.", node)
        if items[0][1] in (INT, LONG, SHORT, BYTE, CHAR):
            self.refuse("API_UNSUPPORTED", "Math.Round d'un entier convertit en decimal en C#, qui n'est pas pris en charge.", node)
        x = self.convert_to(items[0], DOUBLE, node)
        digits: IRExpression | None = None
        mode = "even"
        for arg, (e, t) in zip(node.args[1:], items[1:], strict=True):
            if t.kind == "cls" or arg.kind == "field" and self.class_named(arg.target) == "MidpointRounding":
                mode = self.midpoint(arg)
            elif is_integral(t) and t != LONG and digits is None:
                digits = self.convert_to((e, t), INT, arg)
            else:
                self.refuse("API_UNSUPPORTED", "Math.Round(x, chiffres, mode) : arguments non pris en charge.", arg)
        operands = [x, digits if digits is not None else self.literal("0", "int", INT, node), self.literal(mode, "string", STRING, node)]
        if digits is None and mode == "even":
            return self.api("math.rint", [x], DOUBLE, node)
        return self.api("cs.round", operands, DOUBLE, node)

    def midpoint(self, arg: N) -> str:
        if arg.kind == "field" and self.class_named(arg.target) == "MidpointRounding" and arg.name in _MIDPOINT:
            return _MIDPOINT[arg.name]
        self.refuse("API_UNSUPPORTED", "Le mode d'arrondi s'écrit MidpointRounding.ToEven, AwayFromZero... .", arg)

    def typed_args(self, node: N) -> list[tuple[IRExpression, JT]]:
        out = []
        for a in node.args:
            if a.kind == "field" and self.class_named(a.target) == "MidpointRounding":
                out.append((self.literal(a.name, "string", STRING, a), JT("cls", "System.MidpointRounding")))
            else:
                out.append(self.expr(a))
        return out

    def convert(self, node: N) -> tuple[IRExpression, JT]:
        name = "ToString" if node.name == "toString" else node.name  # the parser names every .ToString( toString
        self.expect_args(node, 1)
        e, t = self.expr(node.args[0])
        if name == "ToInt32":
            if t in (DOUBLE, FLOAT):
                return self.api("cs.toInt32", [self.convert_to((e, t), DOUBLE, node)], INT, node)
            if t == STRING:
                return self.api("cs.parseInt", [e], INT, node)
            if t == LONG:
                return self.api("cs.longToInt32", [e], INT, node)
            if t in (INT, SHORT, BYTE, CHAR):
                return self.cast(e, t, INT, node), INT
            if t == BOOLEAN:
                return IRExpression(_id("cond"), "conditional", operands=(e, self.literal("1", "int", INT, node),
                                    self.literal("0", "int", INT, node)), value_type=ir_type(INT), location=self.loc(node)), INT
        if name == "ToInt64":
            if t in (DOUBLE, FLOAT):
                return self.api("cs.toInt64", [self.convert_to((e, t), DOUBLE, node)], LONG, node)
            if t == STRING:
                return self.api("cs.parseLong", [e], LONG, node)
            if t in (INT, SHORT, BYTE, CHAR, LONG):
                return self.cast(e, t, LONG, node), LONG
        if name == "ToDouble":
            if t == STRING:
                return self.api("cs.parseDouble", [e], DOUBLE, node)
            if is_numeric(t) and t != CHAR:
                return self.cast(e, t, DOUBLE, node), DOUBLE
        if name == "ToString":
            self.printable(t, node.args[0])
            if t.kind in ("prim", "string"):
                return self.api("cs.str", [e], STRING, node)
        if name == "ToChar" and t in (INT, SHORT, BYTE, LONG):
            self.refuse("API_UNSUPPORTED", "Convert.ToChar n'est pas pris en charge : écrivez (char) n.", node)
        self.refuse("API_UNSUPPORTED", f"Convert.{name}({t}) n'est pas pris en charge.", node)

    def array_static(self, node: N) -> tuple[IRExpression, JT]:
        name = node.name
        items = self.typed_args(node)
        if not items or items[0][1].kind != "array" or items[0][1].elem is None:
            self.refuse("API_UNSUPPORTED", f"Array.{name} sur un tableau seulement.", node)
        array, at = items[0]
        elem = at.elem
        assert elem is not None
        if name == "Sort" and len(items) == 1:
            if elem == STRING:
                self.refuse("CULTURE_UNSUPPORTED", "Array.Sort de chaînes suit l'ordre de la culture en .NET (a < B), "
                            "différent de l'ordre des codes de Java : non pris en charge.", node)
            if elem.kind != "prim":
                self.refuse("API_UNSUPPORTED", "Array.Sort d'objets demande un comparateur : non pris en charge.", node)
            return self.api("cs.sortArray", [array], VOID, node)
        if name == "Reverse" and len(items) == 1:
            return self.api("cs.reverseArray", [array], VOID, node)
        if name == "IndexOf" and len(items) == 2:
            if elem.kind not in ("prim", "string"):
                self.refuse("API_UNSUPPORTED", "Array.IndexOf d'objets n'est pas pris en charge.", node)
            return self.api("cs.arrayIndexOf", [array, self.convert_to(items[1], elem, node)], INT, node)
        if name == "Fill" and len(items) == 2:
            return self.api("array.fill", [array, self.convert_to(items[1], elem, node)], VOID, node)
        if name == "Exists" or name == "Find" or name == "ForEach" or name == "ConvertAll":
            self.refuse("LAMBDA_UNSUPPORTED", f"Array.{name} demande un délégué : non pris en charge.", node)
        self.refuse("API_UNSUPPORTED", f"Array.{name} n'est pas pris en charge sous cette forme.", node)

    def string_static(self, node: N) -> tuple[IRExpression, JT]:
        name = node.name
        if name == "Format":
            if not node.args:
                self.refuse("API_UNSUPPORTED", "string.Format demande un format.", node)
            return self.composite(node, node.args), STRING
        if name == "Join":
            if len(node.args) < 2:
                self.refuse("API_UNSUPPORTED", "string.Join(séparateur, valeurs) attendu.", node)
            items = self.typed_args(node)
            sep, st = items[0]
            if st == CHAR:
                sep, st = self.api("value.toString", [sep], STRING, node)
            if st != STRING:
                self.refuse("API_UNSUPPORTED", "Le séparateur de string.Join est une chaîne ou un caractère.", node)
            if len(items) == 2 and items[1][1].kind in ("array", "list"):
                kind = items[1][1]
                assert kind.elem is not None
                if kind.elem.kind == "cls" and self.is_throwable(kind.elem) or kind.elem.kind in ("array", "list"):
                    self.refuse("API_UNSUPPORTED", "string.Join de ces éléments n'est pas pris en charge.", node)
                return self.api("cs.join", [sep, items[1][0]], STRING, node)
            parts = []
            for (e, t), arg in zip(items[1:], node.args[1:], strict=True):
                self.printable(t, arg)
                parts.append(self.text_of(e, t, arg))
            return self.api("cs.joinItems", [sep, *parts], STRING, node)
        if name == "Concat":
            items = self.typed_args(node)
            if not items or any(t.kind in ("array", "list") for _, t in items):
                self.refuse("API_UNSUPPORTED", "string.Concat de valeurs simples seulement.", node)
            parts = []
            for (e, t), arg in zip(items, node.args, strict=True):
                self.printable(t, arg)
                parts.append(self.text_of(e, t, arg))
            if len(parts) == 1:
                return self.api("cs.str", [parts[0]], STRING, node)
            return IRExpression(_id("cat"), "call", operator="concat", operands=tuple(parts), value_type=ir_type(STRING),
                                location=self.loc(node)), STRING
        if name in ("IsNullOrEmpty", "IsNullOrWhiteSpace"):
            self.expect_args(node, 1)
            e, t = self.expr(node.args[0])
            if t != STRING:
                self.refuse("TYPE_ERROR", f"string.{name} attend une chaîne.", node)
            return self.api("string.isEmpty" if name == "IsNullOrEmpty" else "cs.isBlank", [e], BOOLEAN, node)
        if name == "CompareOrdinal" and len(node.args) == 2:
            items = self.typed_args(node)
            if all(t == STRING for _, t in items):
                return self.api("string.compareTo", [e for e, _ in items], INT, node)
        if name in ("Compare", "Equals") and len(node.args) >= 2:
            if name == "Equals" and len(node.args) == 2:
                items = self.typed_args(node)
                if all(t == STRING for _, t in items):
                    return self.api("string.equals", [e for e, _ in items], BOOLEAN, node)
            self.refuse("CULTURE_UNSUPPORTED", f"string.{name} compare selon la culture en .NET (a < B), différemment "
                        "de Java : utilisez string.CompareOrdinal.", node)
        self.refuse("API_UNSUPPORTED", f"string.{name} n'est pas pris en charge sous cette forme.", node)

    def value_static(self, owner: str, node: N) -> tuple[IRExpression, JT]:
        name = node.name
        prim = _VALUE_TYPES[owner]
        items = self.typed_args(node)
        if name == "Parse":
            if len(items) != 1 or items[0][1] != STRING:
                self.refuse("API_UNSUPPORTED", f"{owner}.Parse(chaine) seulement (sans style ni culture).", node)
            if owner == "int":
                return self.api("cs.parseInt", [items[0][0]], INT, node)
            if owner == "long":
                return self.api("cs.parseLong", [items[0][0]], LONG, node)
            if owner == "double":
                return self.api("cs.parseDouble", [items[0][0]], DOUBLE, node)
            if owner == "bool":
                return self.api("cs.parseBool", [items[0][0]], BOOLEAN, node)
            self.refuse("API_UNSUPPORTED", f"{owner}.Parse n'est pas pris en charge.", node)
        if name == "TryParse":
            self.refuse("REF_PARAMETER_UNSUPPORTED", f"{owner}.TryParse demande un paramètre out : non pris en charge.", node)
        if owner == "double" or owner == "float":
            tests = {"IsNaN": "double.isNaN", "IsInfinity": "double.isInfinite", "IsFinite": "double.isFinite",
                     "IsPositiveInfinity": "cs.isPositiveInfinity", "IsNegativeInfinity": "cs.isNegativeInfinity"}
            if name in tests and len(items) == 1:
                return self.api(tests[name], [self.convert_to(items[0], prim, node)], BOOLEAN, node)
        if owner == "char":
            if len(items) != 1 or items[0][1] != CHAR:
                if name == "IsDigit" and len(items) == 2:
                    self.refuse("API_UNSUPPORTED", "char.IsDigit(chaine, indice) n'est pas pris en charge : char.IsDigit(s[i]).", node)
                self.refuse("API_UNSUPPORTED", f"char.{name} attend un caractère (char).", node)
            if name in _CHAR_TESTS:
                return self.api(f"cs.char{name}", [items[0][0]], BOOLEAN, node)
            if name in ("ToUpper", "ToLower", "ToUpperInvariant", "ToLowerInvariant"):
                java = "toUpperCase" if name.startswith("ToUpper") else "toLowerCase"
                return self.api(f"char.{java}", [items[0][0]], CHAR, node)
            if name == "ToString":
                return self.api("value.toString", [items[0][0]], STRING, node)
            self.refuse("API_UNSUPPORTED", f"char.{name} n'est pas pris en charge.", node)
        if name in ("Max", "Min") and len(items) == 2 and owner in ("int", "long", "double"):
            return self.api(f"math.{name.lower()}", [self.convert_to(i, prim, node) for i in items], prim, node)
        self.refuse("API_UNSUPPORTED", f"{owner}.{name} n'est pas pris en charge.", node)

    def library_method(self, receiver: IRExpression, rt: JT, node: N) -> tuple[IRExpression, JT]:
        name = node.name
        items = self.typed_args(node)
        count = len(items)
        if name == "GetType":
            self.refuse("REFLECTION_UNSUPPORTED", "GetType() n'est pris en charge que dans e.GetType().Name.", node)
        if name == "GetHashCode":
            self.refuse("IDENTITY_UNSUPPORTED", "GetHashCode dépend de l'implémentation (.NET le rend aléatoire par exécution).", node)
        if rt == STRING:
            return self.cs_string_method(receiver, name, items, node)
        if rt == BUILDER:
            return self.cs_builder_method(receiver, name, items, node)
        if rt.kind == "list":
            return self.cs_list_method(receiver, rt, name, items, node)
        if rt.kind == "array":
            if name in ("Clone", "CopyTo", "GetLength", "GetValue", "SetValue"):
                self.refuse("API_UNSUPPORTED", f"Array.{name} n'est pas pris en charge.", node)
            if name in _LINQ:
                self.refuse("LINQ_UNSUPPORTED", f"{name} (LINQ) n'est pas pris en charge.", node)
            self.refuse("API_UNSUPPORTED", f"Méthode de tableau non prise en charge : {name}.", node)
        if rt.kind == "prim":
            return self.value_method(receiver, rt, name, items, node)
        if self.is_throwable(rt):
            if name == "toString":
                self.refuse("EXCEPTION_PRINT_UNSUPPORTED", "e.ToString() écrit la pile d'appels, qui diffère entre .NET et Java : "
                            "utilisez e.Message.", node)
            self.refuse("API_UNSUPPORTED", f"Méthode d'exception non prise en charge : {name}.", node)
        found = self.info(rt)
        if found is not None:
            if name == "toString" and count == 0:
                return self.api("value.toString", [receiver], STRING, node)
            if name == "Equals":
                self.refuse("IDENTITY_UNSUPPORTED", "Equals sur un objet n'est pas pris en charge : comparez avec ==.", node)
            self.refuse("UNKNOWN_NAME", f"Méthode inconnue : {found.name}.{name}.", node)
        self.refuse("API_UNSUPPORTED", f"Méthode non prise en charge : {name}.", node)

    def value_method(self, receiver: IRExpression, rt: JT, name: str, items: list[tuple[IRExpression, JT]],
                     node: N) -> tuple[IRExpression, JT]:
        count = len(items)
        if name == "toString":
            if count == 0:
                return self.api("cs.str", [receiver], STRING, node)
            if count == 1:
                fmt = node.args[0]
                if fmt.kind != "literal" or fmt.type != "string":
                    self.refuse("FORMAT_UNSUPPORTED", "Le format de ToString est une chaîne littérale.", fmt)
                if fmt.value == "":
                    return self.api("cs.str", [receiver], STRING, node)
                return self.format_spec(receiver, rt, fmt.value, node), STRING
        if name == "CompareTo" and count == 1:
            other = items[0]
            if other[1] != rt and not widens(other[1], rt):
                self.refuse("TYPE_ERROR", f"CompareTo entre {rt} et {other[1]}.", node)
            if rt in (DOUBLE, FLOAT):
                return self.api("cs.compareDouble", [self.cast(receiver, rt, DOUBLE, node), self.convert_to(other, DOUBLE, node)],
                                INT, node)
            if rt == CHAR:
                return IRExpression(_id("bin"), "binary", operator="-", operands=(self.cast(receiver, CHAR, INT, node),
                                    self.cast(other[0], CHAR, INT, node)), value_type=ir_type(INT), location=self.loc(node)), INT
            if rt == BOOLEAN:
                return self.api("value.compare", [receiver, other[0]], INT, node)
            if rt in (SHORT, BYTE):
                return IRExpression(_id("bin"), "binary", operator="-", operands=(self.cast(receiver, rt, INT, node),
                                    self.convert_to(other, INT, node)), value_type=ir_type(INT), location=self.loc(node)), INT
            return self.api("value.compare", [receiver, self.convert_to(other, rt, node)], INT, node)
        if name == "Equals" and count == 1:
            other = items[0]
            if other[1] != rt:
                self.refuse("API_UNSUPPORTED", f"Equals entre {rt} et {other[1]} compare des types différents (faux en .NET).", node)
            if rt in (DOUBLE, FLOAT):
                return self.api("cs.equalsDouble", [self.cast(receiver, rt, DOUBLE, node), self.cast(other[0], rt, DOUBLE, node)],
                                BOOLEAN, node)
            return IRExpression(_id("bin"), "binary", operator="==", operands=(receiver, other[0]), value_type=ir_type(BOOLEAN),
                                location=self.loc(node)), BOOLEAN
        self.refuse("API_UNSUPPORTED", f"{rt}.{name} n'est pas pris en charge.", node)

    def cs_string_method(self, s: IRExpression, name: str, items: list[tuple[IRExpression, JT]], node: N) -> tuple[IRExpression, JT]:
        count = len(items)
        kinds = [t for _, t in items]
        args = [e for e, _ in items]

        def index(i: int) -> IRExpression:
            return self.index_value(args[i], kinds[i], node.args[i])

        if name == "Substring" and count in (1, 2):
            return self.api("cs.substring", [s, *(index(i) for i in range(count))], STRING, node)
        if name in ("IndexOf", "LastIndexOf") and count in (1, 2) and kinds[0] in (CHAR, STRING):
            if kinds[0] == STRING:
                self.warn(CULTURE_CODE, f"{name}(string) compare selon la culture en .NET : le résultat suit la culture "
                          "invariante (comparaison des codes), comme Java.", node)
            if count == 2:
                if name == "LastIndexOf":
                    self.refuse("API_UNSUPPORTED", "LastIndexOf(valeur, début) n'est pas pris en charge.", node)
                return self.api("cs.indexOf", [s, args[0], index(1)], INT, node)
            return self.api(f"string.{name[0].lower() + name[1:]}", [s, args[0]], INT, node)
        if name == "Contains" and count == 1 and kinds[0] in (STRING, CHAR):
            return self.api("cs.contains", [s, args[0]], BOOLEAN, node)
        if name in ("StartsWith", "EndsWith") and count == 1 and kinds[0] in (STRING, CHAR):
            if kinds[0] == STRING:
                self.warn(CULTURE_CODE, f"{name}(string) compare selon la culture en .NET : le résultat suit la culture "
                          "invariante (comparaison des codes), comme Java.", node)
            return self.api(f"cs.{name[0].lower() + name[1:]}", [s, args[0]], BOOLEAN, node)
        if name == "Equals" and count == 1 and kinds[0] == STRING:
            return self.api("string.equals", [s, args[0]], BOOLEAN, node)
        if name in ("CompareTo",):
            self.refuse("CULTURE_UNSUPPORTED", "CompareTo compare les chaînes selon la culture en .NET (a < B), différemment "
                        "de Java : utilisez string.CompareOrdinal(a, b).", node)
        if name in ("ToUpper", "ToLower", "ToUpperInvariant", "ToLowerInvariant") and count == 0:
            return self.api("cs.toUpper" if name.startswith("ToUpper") else "cs.toLower", [s], STRING, node)
        if name in ("Trim", "TrimStart", "TrimEnd"):
            if any(t != CHAR for t in kinds):
                self.refuse("API_UNSUPPORTED", f"{name} attend des caractères (char).", node)
            return self.api(f"cs.{name[0].lower() + name[1:]}", [s, *args], STRING, node)
        if name in ("PadLeft", "PadRight") and count in (1, 2):
            if count == 2 and kinds[1] != CHAR:
                self.refuse("API_UNSUPPORTED", f"{name}(largeur, caractère) attendu.", node)
            pad = args[1] if count == 2 else self.literal(" ", "char", CHAR, node)
            return self.api(f"cs.{name[0].lower() + name[1:]}", [s, self.convert_to(items[0], INT, node), pad], STRING, node)
        if name == "Insert" and count == 2 and kinds[1] == STRING:
            return self.api("cs.insert", [s, index(0), args[1]], STRING, node)
        if name == "Remove" and count in (1, 2):
            return self.api("cs.remove", [s, *(index(i) for i in range(count))], STRING, node)
        if name == "Replace" and count == 2:
            if kinds[0] == kinds[1] == CHAR:
                return self.api("string.replace", [s, *args], STRING, node)
            if kinds[0] == kinds[1] == STRING:
                return self.api("cs.replace", [s, *args], STRING, node)
            self.refuse("API_UNSUPPORTED", "Replace(char, char) ou Replace(string, string) seulement.", node)
        if name == "Split":
            if count >= 1 and all(t == CHAR for t in kinds):
                return self.api("cs.splitChars", [s, *args], JT("array", elem=STRING), node)
            if count == 1 and kinds[0] == STRING:
                return self.api("cs.split", [s, args[0]], JT("array", elem=STRING), node)
            self.refuse("API_UNSUPPORTED", "Split(caractères...) ou Split(chaine) seulement (sans options ni nombre).", node)
        if name == "ToCharArray" and count == 0:
            return self.api("string.toCharArray", [s], JT("array", elem=CHAR), node)
        if name == "toString" and count == 0:
            return s, STRING
        if name in ("Normalize", "IsNormalized", "Format", "Intern"):
            self.refuse("API_UNSUPPORTED", f"string.{name} n'est pas pris en charge.", node)
        if name in _LINQ:
            self.refuse("LINQ_UNSUPPORTED", f"{name} (LINQ) n'est pas pris en charge.", node)
        self.refuse("API_UNSUPPORTED", f"string.{name} n'est pas pris en charge sous cette forme.", node)

    def cs_builder_method(self, sb: IRExpression, name: str, items: list[tuple[IRExpression, JT]],
                          node: N) -> tuple[IRExpression, JT]:
        count = len(items)
        kinds = [t for _, t in items]
        args = [e for e, _ in items]
        if name == "Append" and count == 1:
            t = kinds[0]
            if t.kind in ("array", "list"):
                if t == JT("array", elem=CHAR):
                    return self.api("sb.append", [sb, self.api("string.fromChars", [args[0]], STRING, node)[0]], BUILDER, node)
                self.printable(t, node.args[0])
            self.printable(t, node.args[0])
            return self.api("sb.append", [sb, self.text_of(args[0], t, node.args[0])], BUILDER, node)
        if name == "AppendLine" and count <= 1:
            if count == 1 and kinds[0] != STRING:
                self.refuse("TYPE_ERROR", "AppendLine attend une chaîne (string).", node)
            return self.api("cs.appendLine", [sb, *args], BUILDER, node)
        if name == "Insert" and count == 2:
            self.printable(kinds[1], node.args[1])
            if kinds[1].kind in ("array", "list"):
                self.refuse("API_UNSUPPORTED", "Insert d'un tableau n'est pas pris en charge.", node)
            text = self.text_of(args[1], kinds[1], node.args[1])
            if kinds[1] not in (STRING, DOUBLE, FLOAT, BOOLEAN):
                text = self.api("cs.str", [args[1]], STRING, node)[0]
            return self.api("cs.sbInsert", [sb, self.index_value(args[0], kinds[0], node.args[0]), text], BUILDER, node)
        if name == "Remove" and count == 2:
            return self.api("cs.sbRemove", [sb, *(self.index_value(a, t, n) for a, t, n in zip(args, kinds, node.args, strict=True))],
                            BUILDER, node)
        if name == "Replace" and count == 2:
            if kinds[0] == kinds[1] and kinds[0] in (STRING, CHAR):
                return self.api("cs.sbReplace", [sb, *args], BUILDER, node)
            self.refuse("API_UNSUPPORTED", "Replace(string, string) ou Replace(char, char) seulement.", node)
        if name == "Clear" and count == 0:
            return self.api("cs.sbClear", [sb], BUILDER, node)
        if name == "toString" and count == 0:
            return self.api("value.toString", [sb], STRING, node)
        if name == "Equals":
            self.refuse("IDENTITY_UNSUPPORTED", "StringBuilder.Equals n'est pas pris en charge.", node)
        self.refuse("API_UNSUPPORTED", f"StringBuilder.{name} n'est pas pris en charge sous cette forme.", node)

    def cs_list_method(self, lst: IRExpression, lt: JT, name: str, items: list[tuple[IRExpression, JT]],
                       node: N) -> tuple[IRExpression, JT]:
        elem = lt.elem
        assert elem is not None
        count = len(items)
        kinds = [t for _, t in items]
        args = [e for e, _ in items]

        def element(i: int) -> IRExpression:
            return self.assign_convert(args[i], kinds[i], elem, node.args[i], invocation=False)

        def index(i: int) -> IRExpression:
            return self.index_value(args[i], kinds[i], node.args[i])

        floating = elem in (DOUBLE, FLOAT)
        if name == "Add" and count == 1:
            return self.api("list.add", [lst, element(0)], VOID, node)
        if name == "Insert" and count == 2:
            return self.api("cs.listInsert", [lst, index(0), element(1)], VOID, node)
        if name == "RemoveAt" and count == 1:
            return self.api("cs.listRemoveAt", [lst, index(0)], VOID, node)
        if name == "Remove" and count == 1:
            return self.api("cs.listRemove", [lst, element(0)], BOOLEAN, node)
        if name in ("Contains", "IndexOf", "LastIndexOf") and count == 1:
            if elem.kind == "cls" and not floating:
                pass
            callee = {"Contains": "cs.listContains", "IndexOf": "cs.listIndexOf", "LastIndexOf": "cs.listLastIndexOf"}[name]
            return self.api(callee, [lst, element(0)], BOOLEAN if name == "Contains" else INT, node)
        if name == "Clear" and count == 0:
            return self.api("list.clear", [lst], VOID, node)
        if name == "Sort" and count == 0:
            if elem == STRING:
                self.refuse("CULTURE_UNSUPPORTED", "List<string>.Sort suit l'ordre de la culture en .NET (a < B), différent de "
                            "l'ordre des codes de Java : non pris en charge.", node)
            if elem.kind != "prim":
                self.refuse("API_UNSUPPORTED", "Sort d'objets demande un comparateur : non pris en charge.", node)
            return self.api("cs.sortList", [lst], VOID, node)
        if name == "Reverse" and count == 0:
            return self.api("list.reverse", [lst], VOID, node)
        if name == "AddRange" and count == 1:
            if kinds[0] == lt:
                return self.api("cs.addAll", [lst, args[0]], VOID, node)
            if kinds[0].kind == "array" and kinds[0].elem == elem:
                return self.api("cs.addArray", [lst, args[0]], VOID, node)
            self.refuse("TYPE_ERROR", f"AddRange d'un {kinds[0]} dans une {lt}.", node)
        if name == "ToArray" and count == 0:
            if elem in (INT, LONG, DOUBLE, STRING, CHAR, BOOLEAN):
                return self.api("cs.toArray", [lst], JT("array", elem=elem), node)
            self.refuse("API_UNSUPPORTED", f"ToArray d'une {lt} n'est pas pris en charge.", node)
        if name in ("Exists", "Find", "FindAll", "FindIndex", "RemoveAll", "ForEach", "TrueForAll", "ConvertAll"):
            self.refuse("LAMBDA_UNSUPPORTED", f"List.{name} demande un délégué : non pris en charge.", node)
        if name in ("Where", "Select", "Count", "Any", "All", "First", "Last", "OrderBy", "Distinct", "ToList", "Sum", "Max",
                    "Min", "Average", "Skip", "Take"):
            self.refuse("LINQ_UNSUPPORTED", f"{name} (LINQ) n'est pas pris en charge.", node)
        if name == "toString":
            self.printable(lt, node)
        self.refuse("API_UNSUPPORTED", f"List.{name} n'est pas pris en charge sous cette forme.", node)

    def index_value(self, e: IRExpression, t: JT, at: N) -> IRExpression:
        if t == CHAR:
            return self.cast(e, t, INT, at)
        return super().index_value(e, t, at)


class _RethrowItems(list):  # type: ignore[type-arg]
    """The statements of a catch body, with the name of the exception it handles (for `throw;`)."""

    def __init__(self, items: list[N], name: str) -> None:
        super().__init__(items)
        self.name = name


def _RethrowScope(body: N, name: str) -> N:
    return N("block", body, items=_RethrowItems(body.items, name))


def _same(a: N, b: N) -> bool:
    """Two expressions that name the same variable or field (`xs`, `this.xs`)."""
    def key(n: N) -> str | None:
        if n.kind == "name":
            return str(n.name)
        if n.kind == "field" and n.target.kind == "this":
            return str(n.name)
        if n.kind == "paren":
            return key(n.inner)
        return None
    ka, kb = key(a), key(b)
    return ka is not None and ka == kb


def _dotted(node: N) -> str | None:
    if node.kind == "name":
        return str(node.name)
    if node.kind == "field":
        head = _dotted(node.target)
        return f"{head}.{node.name}" if head is not None else None
    return None


def _constant_long(node: N | None) -> bool:
    """Whether a constant expression is written with a long literal (its type is long)."""
    if node is None:
        return False
    if node.kind == "literal":
        return bool(node.type == "long")
    if node.kind == "paren":
        return _constant_long(node.inner)
    if node.kind == "unary":
        return _constant_long(node.operand)
    if node.kind == "binary":
        return _constant_long(node.left) or _constant_long(node.right)
    if node.kind == "field" and node.target.kind == "name":
        return node.target.name in ("long", "Int64")
    return False


def _cs_constant(node: N | None, owner: CsLowerer) -> object:
    """The value of a constant integer expression (C# literal, named constant, int.MaxValue...), or None."""
    if node is None:
        return None
    kind = node.kind
    if kind == "paren":
        return _cs_constant(node.inner, owner)
    if kind == "literal":
        if node.type in ("int", "long"):
            return int(node.value)
        if node.type == "char":
            return ord(node.value)
        return None
    if kind == "unary" and node.op in ("-", "+"):
        inner = _cs_constant(node.operand, owner)
        return (-inner if node.op == "-" else inner) if isinstance(inner, int) else None
    if kind == "name" and owner.lookup_local(node.name) is not None:
        local = owner.lookup_local(node.name)
        return owner.local_consts.get(node.name) if local is not None and local.final else None
    if kind == "name":
        f = owner.find_field(owner.cls, node.name)
        if f is not None and f.static and f.final and f.const is not None:
            try:
                return int(str(f.const)) if not isinstance(f.const, str) or re.fullmatch(r"-?\d+", f.const) else None
            except (TypeError, ValueError):
                return None
        return None
    if kind == "field" and node.target.kind == "name":
        owner_name = owner.class_named(node.target)
        if isinstance(owner_name, str) and (owner_name, node.name) in _CONSTANT_VALUES:
            return _CONSTANT_VALUES[(owner_name, node.name)]
        if isinstance(owner_name, ClassInfo) and node.name in owner_name.fields:
            f = owner_name.fields[node.name]
            if f.static and f.final and isinstance(f.const, int):
                return f.const
    if kind == "binary" and node.op in ("+", "-", "*"):
        a, b = _cs_constant(node.left, owner), _cs_constant(node.right, owner)
        if isinstance(a, int) and isinstance(b, int):
            return a + b if node.op == "+" else a - b if node.op == "-" else a * b
    return None


def _parse_composite(text: str) -> list[object] | None:
    """The pieces of a composite format: text, and (index, alignment, format) for each hole; None if malformed."""
    pieces: list[object] = []
    buf: list[str] = []
    i = 0
    while i < len(text):
        c = text[i]
        if c == "{":
            if text.startswith("{{", i):
                buf.append("{")
                i += 2
                continue
            end = text.find("}", i)
            if end < 0:
                return None
            hole = text[i + 1:end]
            match = re.fullmatch(r"\s*(\d+)\s*(?:,\s*(-?\d+)\s*)?(?::([^{}]*))?", hole)
            if match is None:
                return None
            if buf:
                pieces.append("".join(buf))
                buf = []
            pieces.append((int(match.group(1)), int(match.group(2)) if match.group(2) else None, match.group(3)))
            i = end + 1
            continue
        if c == "}":
            if text.startswith("}}", i):
                buf.append("}")
                i += 2
                continue
            return None
        buf.append(c)
        i += 1
    if buf:
        pieces.append("".join(buf))
    return pieces


__all__ = ["CS_EXCEPTIONS", "CsLowerer", "FieldInfo", "_integer", "_names_in", "cs_exception"]


class CsPythonLowerer(CsLowerer):
    """Towards Python: a module exports every class it declares, whatever its namespace, so the rule of Java (one
    public class per file, none usable from a package if it is in the global namespace) does not apply."""

    def check_access(self, found: ClassInfo, at: N | None) -> None:
        return None

