"""Syntax of the C# subset: the tree of the Java front end (languages/java/source/parser.py), extended.

The parser writes C# in the nodes and types of the Java parser, so that the Java lowering types it: `string` is the
TypeRef `String`, `bool` is `boolean`, `List<int>` is `List<Integer>`, a constructor initializer `: base(x)` is a
`super(x)` call at the head of its body, `foreach (var x in xs)` is a `foreach` node. What C# adds and Java lacks
gets its own node: an interpolated string ("interp"), a rethrow ("rethrow"), a property (a field or a getter method
marked as such). Anything outside the subset stops the parse with the code that names it.
"""

from __future__ import annotations

from languages.java.source.lexer import LexError, Token
from languages.java.source.parser import N, ParseFailure, Parser, TypeRef

from .lexer import _utf16, tokenize, unescape

# C# type keywords and their Java names (the TypeRef names read by the Java lowering).
VALUE_TYPES = {"bool": "boolean", "sbyte": "byte", "short": "short", "int": "int", "long": "long", "char": "char",
               "float": "float", "double": "double"}
_REFERENCE_TYPES = {"string": "String"}
# Type names of System written with their .NET name.
_SYSTEM_NAMES = {"Boolean": "boolean", "SByte": "byte", "Int16": "short", "Int32": "int", "Int64": "long", "Char": "char",
                 "Single": "float", "Double": "double", "String": "String"}
_BOXES = {"boolean": "Boolean", "byte": "Byte", "short": "Short", "int": "Integer", "long": "Long", "char": "Character",
          "float": "Float", "double": "Double"}
_REFUSED_TYPE_KEYWORDS = {
    "byte": ("UNSIGNED_UNSUPPORTED", "byte est non signé en C# (0 à 255) : type non pris en charge (sbyte l'est)."),
    "uint": ("UNSIGNED_UNSUPPORTED", "Les entiers non signés (uint) ne sont pas pris en charge."),
    "ulong": ("UNSIGNED_UNSUPPORTED", "Les entiers non signés (ulong) ne sont pas pris en charge."),
    "ushort": ("UNSIGNED_UNSUPPORTED", "Les entiers non signés (ushort) ne sont pas pris en charge."),
    "decimal": ("DECIMAL_UNSUPPORTED", "Le type decimal n'est pas pris en charge."),
    "object": ("OBJECT_UNSUPPORTED", "Le type object n'est pas pris en charge."),
}
_REFUSED_TYPE_NAMES = {
    "nint": ("UNSIGNED_UNSUPPORTED", "Les entiers natifs (nint) ne sont pas pris en charge."),
    "nuint": ("UNSIGNED_UNSUPPORTED", "Les entiers natifs (nuint) ne sont pas pris en charge."),
    "dynamic": ("DYNAMIC_UNSUPPORTED", "Le type dynamic n'est pas pris en charge."),
    "Byte": _REFUSED_TYPE_KEYWORDS["byte"], "UInt32": _REFUSED_TYPE_KEYWORDS["uint"], "UInt64": _REFUSED_TYPE_KEYWORDS["ulong"],
    "UInt16": _REFUSED_TYPE_KEYWORDS["ushort"], "Decimal": _REFUSED_TYPE_KEYWORDS["decimal"], "Object": _REFUSED_TYPE_KEYWORDS["object"],
}
_ACCESS = {"public", "protected", "internal", "private"}
_MODIFIERS = _ACCESS | {"static", "readonly", "const", "sealed", "override"}
_REFUSED_MODIFIERS = {
    "abstract": ("ABSTRACT_UNSUPPORTED", "Les classes et méthodes abstraites ne sont pas prises en charge."),
    "virtual": ("INHERITANCE_UNSUPPORTED", "Les méthodes virtual (redéfinissables) ne sont pas prises en charge."),
    "extern": ("UNSUPPORTED_CONSTRUCT", "Les méthodes extern ne sont pas prises en charge."),
    "unsafe": ("UNSAFE_UNSUPPORTED", "Le code unsafe (pointeurs) n'est pas pris en charge."),
    "volatile": ("THREADS_UNSUPPORTED", "volatile (fils d'exécution) n'est pas pris en charge."),
    "async": ("ASYNC_UNSUPPORTED", "Les méthodes async ne sont pas prises en charge."),
    "partial": ("PARTIAL_UNSUPPORTED", "Les classes et méthodes partial ne sont pas prises en charge."),
    "new": ("INHERITANCE_UNSUPPORTED", "Le modificateur new (masquage d'un membre hérité) n'est pas pris en charge."),
    "required": ("UNSUPPORTED_CONSTRUCT", "Les membres required ne sont pas pris en charge."),
    "file": ("UNSUPPORTED_CONSTRUCT", "Les types file ne sont pas pris en charge."),
    "fixed": ("UNSAFE_UNSUPPORTED", "Les tampons fixed ne sont pas pris en charge."),
}
_CONTEXTUAL_MODIFIERS = {"async", "partial", "required", "file"}
_TYPE_WORDS = {"class", "struct", "interface", "enum", "delegate"}
_ASSIGN = frozenset({"=", "+=", "-=", "*=", "/=", "%=", "<<=", ">>=", ">>>=", "&=", "|=", "^="})
_BINARY = {
    "||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6, "<": 7, ">": 7, "<=": 7, ">=": 7,
    "<<": 8, ">>": 8, ">>>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10,
}
_LITERALS = frozenset({"int", "long", "float", "double", "char", "string"})
# Namespaces a `using` may name (the subset uses nothing else of .NET); the project's own namespaces are added.
LIBRARY_NAMESPACES = frozenset({"System", "System.Collections.Generic", "System.Text", "System.Linq", "System.Globalization",
                                "System.IO", "System.Threading", "System.Threading.Tasks", "System.Net.Http"})


class CsParser(Parser):
    """A C# file. `unit()` returns the node "unit" of the Java parser, with C# fields: `namespace`, `usings`."""

    # -- helpers ------------------------------------------------------------------------
    def word(self, value: str, offset: int = 0) -> bool:
        """A contextual keyword of C# (var, get, set, when, or...): an identifier with that name."""
        token = self.peek(offset) if offset else self.tok
        return token.kind == "ident" and token.value == value

    def refuse_at(self, code: str, message: str, at: Token | N | None = None) -> None:
        self.fail(code, message, at)

    # -- types ---------------------------------------------------------------------------
    def starts_type(self) -> bool:
        token = self.tok
        return token.kind == "keyword" and (token.value in VALUE_TYPES or token.value in _REFERENCE_TYPES
                                            or token.value in _REFUSED_TYPE_KEYWORDS) or token.kind == "ident"

    def type_ref(self, allow_diamond: bool = False) -> TypeRef:
        token = self.tok
        if token.kind == "keyword" and token.value in _REFUSED_TYPE_KEYWORDS:
            code, message = _REFUSED_TYPE_KEYWORDS[token.value]
            self.fail(code, message)
        if token.kind == "keyword" and token.value == "void":
            self.fail("PARSE_ERROR", "void n'est pas un type de variable.")
        if self.at("("):
            self.fail("TUPLE_UNSUPPORTED", "Les tuples ((int, string)...) ne sont pas pris en charge.")
        if token.kind == "keyword" and (token.value in VALUE_TYPES or token.value in _REFERENCE_TYPES):
            self.advance()
            name = VALUE_TYPES.get(token.value) or _REFERENCE_TYPES[token.value]
            args: tuple[TypeRef, ...] = ()
        elif token.kind == "ident":
            if self.word("global") and self.at("::", 1):
                self.fail("UNSUPPORTED_CONSTRUCT", "global:: n'est pas pris en charge.")
            name, token = self.qualified()
            simple = name.removeprefix("System.")
            if simple in _REFUSED_TYPE_NAMES:
                code, message = _REFUSED_TYPE_NAMES[simple]
                self.fail(code, message, token)
            name = _SYSTEM_NAMES.get(simple, name)
            args = self.type_args(allow_diamond)
            if self.at(".") and self.peek().kind == "ident":
                self.fail("NESTED_CLASS_UNSUPPORTED", "Les types imbriqués (A<B>.C) ne sont pas pris en charge.")
        else:
            self.fail("PARSE_ERROR", f"Type attendu, trouvé '{token.value or 'fin du fichier'}'.")
        if self.at("?"):
            self.fail("NULL_UNSUPPORTED", "Les types annulables (T?) ne sont pas pris en charge : null ne l'est pas.")
        if self.at("*"):
            self.fail("UNSAFE_UNSUPPORTED", "Les pointeurs ne sont pas pris en charge.")
        dims = 0
        while self.at("["):
            if self.at(",", 1):
                self.fail("MULTIDIM_UNSUPPORTED", "Les tableaux à plusieurs dimensions (int[,]) ne sont pas pris en charge : "
                          "utilisez des tableaux de tableaux (int[][]).")
            if not self.at("]", 1):
                break
            self.advance()
            self.advance()
            dims += 1
        if self.at("?"):
            self.fail("NULL_UNSUPPORTED", "Les types annulables (T?) ne sont pas pris en charge : null ne l'est pas.")
        return TypeRef(name, args, dims, token)

    def type_args(self, allow_diamond: bool = False) -> tuple[TypeRef, ...]:
        """`<int, string>`: a value type is written as its Java box (List<int> is List<Integer>)."""
        if not self.at("<"):
            return ()
        self.advance()
        args = []
        while True:
            arg = self.type_ref()
            if arg.name in _BOXES and not arg.dims:
                arg = TypeRef(_BOXES[arg.name], (), 0, arg.token)
            args.append(arg)
            if not self.accept(","):
                break
        self.expect(">")
        return tuple(args)

    def generic_ahead(self) -> bool:
        """`Name<...>` followed by `(`: a generic call or creation, not a comparison."""
        if not self.at("<", 1):
            return False
        saved = self.pos
        try:
            self.advance()
            self.type_args()
            return self.at("(") or self.at(".") or self.at("{")
        except (ParseFailure, LexError):
            return False
        finally:
            self.pos = saved

    # -- modifiers -------------------------------------------------------------------------
    def attributes(self) -> None:
        if self.at("["):
            self.fail("ANNOTATION_UNSUPPORTED", "Les attributs ([...]) ne sont pas pris en charge.")

    def modifiers(self) -> tuple[set[str], set[str], Token]:
        """C# modifiers as the Java lowering reads them: public, private, static, final (readonly, const); `notes`
        keeps `const`, `Override` and whether an access modifier was written."""
        first = self.tok
        found: set[str] = set()
        notes: set[str] = set()
        while True:
            self.attributes()
            token = self.tok
            word = token.value
            contextual = token.kind == "ident" and word in _CONTEXTUAL_MODIFIERS and \
                (self.peek().kind in ("ident", "keyword") and self.peek().value not in ("=", "(", ";", ",", "."))
            if token.kind == "keyword" and word in _REFUSED_MODIFIERS or contextual:
                code, message = _REFUSED_MODIFIERS[word]
                self.fail(code, message)
            if token.kind == "keyword" and word in _MODIFIERS:
                if word in notes:
                    self.fail("PARSE_ERROR", f"Modificateur '{word}' répété.")
                notes.add(word)
                self.advance()
                continue
            break
        if notes & _ACCESS:
            notes.add("access")
        if "private" in notes:
            found.add("private")
        elif notes & {"public", "protected", "internal"}:
            found.add("public")
        if "static" in notes or "const" in notes:
            found.add("static")
        if "readonly" in notes or "const" in notes:
            found.add("final")
        if "override" in notes:
            notes.add("Override")
        return found, notes, first

    # -- compilation unit ------------------------------------------------------------------
    def unit(self) -> N:
        first = self.tok
        usings: list[N] = []
        namespace: N | None = None
        types: list[N] = []
        top: list[N] = []  # top-level statements (C# 9): the body of Program.Main
        functions: list[N] = []  # their local functions: static methods of Program
        while self.at("using") or self.word("global") and self.at("using", 1):
            usings.append(self.using())
        while self.tok.kind != "eof":
            if self.accept(";"):
                continue
            if self.at("namespace"):
                if namespace is not None:
                    self.fail("NAMESPACE_UNSUPPORTED", "Un fichier ne déclare qu'un espace de noms dans le sous-ensemble.")
                if top:
                    self.fail("PARSE_ERROR", "Les instructions de premier niveau viennent après les espaces de noms.")
                at = self.advance()
                name, _ = self.qualified()
                namespace = N("namespace", at, name=name)
                if self.accept(";"):  # file-scoped namespace: the rest of the file
                    while self.at("using"):
                        usings.append(self.using())
                    continue
                self.expect("{")
                while self.at("using"):
                    usings.append(self.using())
                while not self.at("}"):
                    if self.tok.kind == "eof":
                        self.fail("PARSE_ERROR", "'}' attendu à la fin de l'espace de noms.")
                    if self.accept(";"):
                        continue
                    if self.at("namespace"):
                        self.fail("NAMESPACE_UNSUPPORTED", "Les espaces de noms imbriqués ne sont pas pris en charge : "
                                  "écrivez namespace A.B.")
                    types.append(self.type_declaration())
                self.expect("}")
                continue
            if self.at("using"):
                self.fail("PARSE_ERROR", "Les directives using viennent en tête du fichier.")
            if self.type_ahead():
                types.append(self.type_declaration())
                continue
            if types and not top:
                self.fail("PARSE_ERROR", "Les instructions de premier niveau précèdent les déclarations de types.")
            function = self.local_function()
            if function is not None:
                functions.append(function)
            else:
                top.extend(self.block_statement(top_level=True))
        if top or functions:
            if namespace is not None:
                self.fail("PARSE_ERROR", "Les instructions de premier niveau ne s'écrivent pas avec un espace de noms "
                          "par fichier.", first)
            types.insert(0, self.program(top, functions, first))
        return N("unit", first, package=None, imports=[], types=types, namespace=namespace, usings=usings,
                 top_level=bool(top))

    def using(self) -> N:
        if self.word("global"):
            self.fail("USING_UNSUPPORTED", "Les directives global using ne sont pas prises en charge.")
        at = self.advance()
        if self.at("static"):
            self.fail("USING_UNSUPPORTED", "using static n'est pas pris en charge.")
        if self.at("(") or self.word("var"):
            self.fail("USING_UNSUPPORTED", "L'instruction using (libération de ressources) n'est pas prise en charge.")
        name, _ = self.qualified()
        if self.at("="):
            self.fail("USING_UNSUPPORTED", "Les alias using X = ... ne sont pas pris en charge.")
        self.expect(";")
        return N("using", at, name=name)

    def type_ahead(self) -> bool:
        """A type declaration: modifiers or attributes, then class, struct, interface, enum, record or delegate."""
        i = 0
        while True:
            token = self.peek(i) if i else self.tok
            if token.kind == "op" and token.value == "[" and i == 0:
                return True  # an attribute: refused by type_declaration
            if token.kind == "keyword" and token.value in _TYPE_WORDS:
                return True
            if token.kind == "ident" and token.value == "record" and self.peek(i + 1).kind in ("ident", "keyword"):
                return True
            if token.kind == "keyword" and (token.value in _MODIFIERS or token.value in _REFUSED_MODIFIERS) and \
                    token.value not in ("const", "readonly", "override", "new"):
                i += 1
                continue
            if token.kind == "ident" and token.value in _CONTEXTUAL_MODIFIERS and self.peek(i + 1).kind == "keyword":
                i += 1
                continue
            return False

    def program(self, statements: list[N], functions: list[N], at: Token) -> N:
        """Top-level statements: the class Program, whose Main runs them (as the C# compiler writes it)."""
        returns = _top_level_return(statements)
        args = N("param", at, name="args", type=TypeRef("String", (), 1, at), final=False)
        body = N("block", at, items=statements)
        main = N("method", at, name="Main", mods={"static", "private"}, notes={"TopLevel"},
                 ret=TypeRef("int", (), 0, at) if returns else None, params=[args], body=body)
        return N("class", at, name="Program", mods=set(), notes={"TopLevel"}, extends=None, members=[*functions, main])

    def local_function(self) -> N | None:
        """A function declared among the top-level statements: `[static] Type Name(params) body`."""
        saved = self.pos
        try:
            if self.at("static"):
                self.advance()
            if self.at("void"):
                self.advance()
            elif self.starts_type():
                self.type_ref()
            else:
                return None
            if self.tok.kind != "ident" or not self.at("(", 1):
                return None
        except ParseFailure:
            return None
        finally:
            self.pos = saved
        static = self.accept("static")
        ret = None
        if not self.accept("void"):
            ret = self.type_ref()
        name = self.ident()
        if self.at("<"):
            self.fail("GENERICS_UNSUPPORTED", "Les fonctions génériques ne sont pas prises en charge.")
        params = self.parameters()
        body = self.method_body(ret is not None, name)
        mods = {"static", "private"}
        return N("method", name, name=name.value, mods=mods, notes={"LocalFunction", *(() if static else ("Capturing",))},
                 ret=ret, params=params, body=body)

    def type_declaration(self) -> N:
        mods, notes, first = self.modifiers()
        token = self.tok
        if token.value in ("interface",) and token.kind == "keyword":
            self.fail("INTERFACE_UNSUPPORTED", "Les interfaces ne sont pas prises en charge.")
        if token.value == "enum" and token.kind == "keyword":
            self.fail("ENUM_UNSUPPORTED", "Les énumérations (enum) ne sont pas prises en charge.")
        if token.value == "struct" and token.kind == "keyword":
            self.fail("STRUCT_UNSUPPORTED", "Les structures (struct) ne sont pas prises en charge.")
        if token.value == "delegate" and token.kind == "keyword":
            self.fail("DELEGATE_UNSUPPORTED", "Les délégués ne sont pas pris en charge.")
        if token.kind == "ident" and token.value == "record":
            self.fail("RECORD_UNSUPPORTED", "Les records ne sont pas pris en charge.")
        if not self.at("class"):
            self.fail("PARSE_ERROR", f"Déclaration de classe attendue, trouvé '{token.value or 'fin du fichier'}'.")
        self.advance()
        name = self.ident()
        if self.at("<"):
            self.fail("GENERICS_UNSUPPORTED", "Les classes génériques ne sont pas prises en charge.")
        if self.at("("):
            self.fail("PRIMARY_CONSTRUCTOR_UNSUPPORTED", "Les constructeurs primaires (class C(int x)) ne sont pas pris en charge.")
        extends = None
        if self.accept(":"):
            extends = self.type_ref()
            if self.at(","):
                self.fail("INTERFACE_UNSUPPORTED", "Une classe n'hérite que d'une classe d'exception dans le sous-ensemble ; "
                          "les interfaces ne sont pas prises en charge.")
        if self.word("where"):
            self.fail("GENERICS_UNSUPPORTED", "Les contraintes de type (where) ne sont pas prises en charge.")
        members = self.class_body(name.value)
        static = "static" in mods
        mods.discard("static")
        mods.discard("final")
        if static:
            for member in members:
                if "static" not in member.mods and member.kind != "constructor":
                    self.fail("PARSE_ERROR", "Une classe static ne déclare que des membres static.", member)
                if member.kind == "constructor":
                    self.fail("PARSE_ERROR", "Une classe static n'a pas de constructeur d'instance.", member)
        return N("class", name, name=name.value, mods=mods, notes=notes | ({"static"} if static else set()), extends=extends,
                 members=members)

    def class_body(self, class_name: str) -> list[N]:
        self.expect("{")
        members: list[N] = []
        while not self.at("}"):
            if self.tok.kind == "eof":
                self.fail("PARSE_ERROR", "'}' attendu à la fin de la classe.")
            if self.accept(";"):
                continue
            members.extend(self.member(class_name))
        self.expect("}")
        return members

    def member(self, class_name: str) -> list[N]:
        mods, notes, first = self.modifiers()
        if "access" not in notes:
            mods.add("private")  # the default access of a member in C#
        token = self.tok
        if token.kind == "keyword" and token.value in _TYPE_WORDS or token.kind == "ident" and token.value == "record" \
                and self.peek().kind == "ident":
            self.fail("NESTED_CLASS_UNSUPPORTED", "Les types imbriqués dans une classe ne sont pas pris en charge.")
        if token.kind == "keyword" and token.value == "event" or self.word("event"):
            self.fail("EVENT_UNSUPPORTED", "Les événements (event) ne sont pas pris en charge.")
        if token.kind == "keyword" and token.value in ("operator", "implicit", "explicit"):
            self.fail("OPERATOR_UNSUPPORTED", "La surcharge d'opérateurs n'est pas prise en charge.")
        if self.at("~"):
            self.fail("UNSUPPORTED_CONSTRUCT", "Les finaliseurs (~C()) ne sont pas pris en charge.")
        if token.kind == "ident" and token.value == class_name and self.at("(", 1):
            if "static" in mods:
                self.fail("INITIALIZER_UNSUPPORTED", "Les constructeurs static ne sont pas pris en charge.")
            self.advance()
            params = self.parameters()
            head: list[N] = []
            if self.accept(":"):
                word = self.tok
                if not (self.at("base") or self.at("this")):
                    self.fail("PARSE_ERROR", "base(...) ou this(...) attendu après ':'.")
                self.advance()
                args = self.arguments()
                head.append(N("expr", word, expr=N("super_call" if word.value == "base" else "this_call", word, args=args)))
            body = self.method_body(False, token)
            body.items[0:0] = head
            return [N("constructor", token, mods=mods, params=params, body=body, notes=notes)]
        if self.at("void"):
            self.advance()
            ret = None
        else:
            if self.at("("):
                self.fail("TUPLE_UNSUPPORTED", "Les tuples ((int, string)) ne sont pas pris en charge.")
            if not self.starts_type():
                self.fail("PARSE_ERROR", f"Membre de classe attendu, trouvé '{token.value or 'fin du fichier'}'.")
            ret = self.type_ref()
        if self.at("this"):
            self.fail("INDEXER_UNSUPPORTED", "Les indexeurs (this[...]) ne sont pas pris en charge.")
        if self.at("operator"):
            self.fail("OPERATOR_UNSUPPORTED", "La surcharge d'opérateurs n'est pas prise en charge.")
        name = self.ident()
        if self.at("."):
            self.fail("INTERFACE_UNSUPPORTED", "Les implémentations explicites d'interface ne sont pas prises en charge.")
        if self.at("<"):
            self.fail("GENERICS_UNSUPPORTED", "Les méthodes génériques ne sont pas prises en charge.")
        if self.at("("):
            params = self.parameters()
            if self.word("where"):
                self.fail("GENERICS_UNSUPPORTED", "Les contraintes de type (where) ne sont pas prises en charge.")
            if self.at(";"):
                self.fail("ABSTRACT_UNSUPPORTED", "Méthode sans corps : les méthodes abstraites ne sont pas prises en charge.")
            name_value = "toString" if name.value == "ToString" and not params else name.value
            body = self.method_body(ret is not None, name)
            return [N("method", name, name=name_value, mods=mods, notes=notes, ret=ret, params=params, body=body)]
        if ret is None:
            self.fail("PARSE_ERROR", "Un champ ne peut pas être de type void.", name)
        if self.at("{") or self.at("=>"):
            return [self.property(name, mods, notes, ret)]
        if "const" in notes and not self.at("="):
            self.fail("PARSE_ERROR", "Une constante a une valeur.", name)
        fields = []
        while True:
            if self.at("["):
                self.fail("PARSE_ERROR", "Les crochets après le nom (int a[]) n'existent pas en C# : écrire int[] a.")
            init = None
            if self.accept("="):
                init = self.var_initializer(ret)
            fields.append(N("field", name, name=name.value, mods=set(mods), type=ret, init=init, notes=notes))
            if not self.accept(","):
                break
            name = self.ident()
        self.expect(";")
        return fields

    def property(self, name: Token, mods: set[str], notes: set[str], ptype: TypeRef) -> N:
        """`T Name { get; set; } = init;` is a field; `T Name => expr;` or `{ get { ... } }` a getter method getName."""
        if "const" in notes:
            self.fail("PARSE_ERROR", "Une constante n'a pas d'accesseurs.", name)
        if self.accept("=>"):
            value = self.expression()
            self.expect(";")
            body = N("block", value, items=[N("return", value, value=value)])
            return self.getter(name, mods, notes, ptype, body)
        self.expect("{")
        accessors: dict[str, N | None] = {}
        writable = False
        while not self.at("}"):
            amods, _, at = self.modifiers()
            if amods - {"private", "public"}:
                self.fail("PROPERTY_UNSUPPORTED", "Modificateur d'accesseur non pris en charge.", at)
            word = self.tok
            if word.kind != "ident" or word.value not in ("get", "set", "init"):
                self.fail("PARSE_ERROR", f"get, set ou init attendu, trouvé '{word.value}'.")
            self.advance()
            if word.value in accessors:
                self.fail("PARSE_ERROR", f"Accesseur {word.value} répété.", word)
            if word.value == "set":
                writable = True
            accessor: N | None = None
            if self.accept(";"):
                accessor = None
            elif self.at("=>"):
                self.advance()
                value = self.expression()
                self.expect(";")
                accessor = N("block", value, items=[N("return" if word.value == "get" else "expr", value, value=value, expr=value)])
            else:
                accessor = self.block()
            accessors[word.value] = accessor
        self.expect("}")
        if "get" not in accessors:
            self.fail("PROPERTY_UNSUPPORTED", "Une propriété sans get n'est pas prise en charge.", name)
        if "set" in accessors and "init" in accessors:
            self.fail("PARSE_ERROR", "set et init ne vont pas ensemble.", name)
        bodies = [b for b in accessors.values() if b is not None]
        if bodies and set(accessors) != {"get"}:
            self.fail("PROPERTY_UNSUPPORTED", "Une propriété avec un accesseur set ou init écrit n'est pas prise en charge "
                      "(seules les propriétés automatiques et les propriétés calculées en lecture le sont).", name)
        if bodies:
            if self.at("="):
                self.fail("PARSE_ERROR", "Une propriété calculée n'a pas de valeur initiale.", name)
            getter = accessors["get"]
            assert getter is not None
            return self.getter(name, mods, notes, ptype, getter)
        init = None
        if self.accept("="):
            init = self.var_initializer(ptype)
            self.expect(";")
        field_mods = set(mods)
        if not writable:
            field_mods.add("final")  # { get; } or { get; init; }: assigned by a constructor or its initializer only
        return N("field", name, name=name.value, mods=field_mods, type=ptype, init=init, notes=notes | {"Property"})

    def getter(self, name: Token, mods: set[str], notes: set[str], ptype: TypeRef, body: N) -> N:
        return N("method", name, name="get" + name.value, mods=mods, notes=notes | {"Property"}, ret=ptype, params=[],
                 body=body, property=name.value)

    def method_body(self, returns: bool, at: Token | N) -> N:
        if self.accept("=>"):
            value = self.expression()
            self.expect(";")
            item = N("return", value, value=value) if returns else N("expr", value, expr=value)
            return N("block", value, items=[item])
        return self.block()

    def parameters(self) -> list[N]:
        self.expect("(")
        params: list[N] = []
        if self.accept(")"):
            return params
        while True:
            self.attributes()
            if self.tok.kind == "keyword" and self.tok.value in ("ref", "out", "in") or self.word("scoped"):
                self.fail("REF_PARAMETER_UNSUPPORTED", f"Les paramètres {self.tok.value} ne sont pas pris en charge.")
            if self.at("params"):
                self.fail("VARARGS_UNSUPPORTED", "Les paramètres params ne sont pas pris en charge.")
            if self.at("this"):
                self.fail("EXTENSION_UNSUPPORTED", "Les méthodes d'extension ne sont pas prises en charge.")
            ptype = self.type_ref()
            name = self.ident()
            if self.at("="):
                self.fail("OPTIONAL_PARAMETER_UNSUPPORTED", "Les paramètres optionnels (valeur par défaut) ne sont pas pris "
                          "en charge.")
            params.append(N("param", name, name=name.value, type=ptype, final=False))
            if not self.accept(","):
                break
        self.expect(")")
        return params

    # -- statements ---------------------------------------------------------------------
    def is_declaration(self) -> bool:
        token = self.tok
        if token.kind == "keyword" and (token.value in VALUE_TYPES or token.value in _REFERENCE_TYPES or
                                        token.value in _REFUSED_TYPE_KEYWORDS or token.value == "const"):
            return not (self.at(".", 1))  # int.Parse(...) is an expression
        if token.kind == "keyword" and token.value == "ref":
            self.fail("REF_PARAMETER_UNSUPPORTED", "Les variables ref ne sont pas prises en charge.")
        if token.kind != "ident":
            return False
        if token.value == "var" and self.peek().kind == "ident":
            return True
        if token.value == "var" and self.at("(", 1):
            self.fail("TUPLE_UNSUPPORTED", "La déconstruction (var (a, b) = ...) n'est pas prise en charge.")
        saved = self.pos
        try:
            self.type_ref()
            return self.tok.kind == "ident"
        except ParseFailure:
            return False
        finally:
            self.pos = saved

    def block_statement(self, top_level: bool = False) -> list[N]:
        token = self.tok
        if token.kind == "keyword" and token.value in _TYPE_WORDS:
            self.fail("NESTED_CLASS_UNSUPPORTED", "Les types locaux ne sont pas pris en charge.")
        if self.at("static") or self.word("async") and self.peek().kind in ("keyword", "ident"):
            self.fail("LOCAL_FUNCTION_UNSUPPORTED", "Les fonctions locales ne sont pas prises en charge.")
        if self.at("using") or self.word("await") and self.at("using", 1):
            self.fail("USING_UNSUPPORTED", "L'instruction using (libération de ressources) n'est pas prise en charge.")
        if self.is_declaration():
            saved = self.pos
            try:
                self.accept("const")
                if self.word("var"):
                    self.advance()
                else:
                    self.type_ref()
                function = self.tok.kind == "ident" and self.at("(", 1)
            finally:
                self.pos = saved
            if function:
                self.fail("LOCAL_FUNCTION_UNSUPPORTED", "Les fonctions locales ne sont pas prises en charge (seules celles des "
                          "instructions de premier niveau le sont).")
            decls = self.local_declaration()
            self.expect(";")
            return decls
        if self.at("void") and self.peek().kind == "ident" and self.at("(", 2):
            self.fail("LOCAL_FUNCTION_UNSUPPORTED", "Les fonctions locales ne sont pas prises en charge.")
        return [self.statement()]

    def local_declaration(self) -> list[N]:
        const = self.accept("const")
        if self.tok.kind == "ident" and self.tok.value == "var" and self.peek().kind == "ident":
            if const:
                self.fail("PARSE_ERROR", "const var n'existe pas.")
            token = self.advance()
            vtype: TypeRef = TypeRef("var", (), 0, token)
        else:
            vtype = self.type_ref()
        decls = []
        while True:
            name = self.ident()
            init = None
            if self.accept("="):
                if self.at("ref"):
                    self.fail("REF_PARAMETER_UNSUPPORTED", "Les références (ref) ne sont pas prises en charge.")
                init = self.var_initializer(vtype)
            elif const:
                self.fail("PARSE_ERROR", "Une constante locale a une valeur.", name)
            decls.append(N("local", name, name=name.value, type=vtype, init=init, final=const, const=const))
            if not self.accept(","):
                break
        return decls

    def var_initializer(self, declared: TypeRef | None = None) -> N:  # type: ignore[override]
        if self.at("{"):
            return self.array_initializer()
        value = self.expression()
        if value.kind == "new" and value.type is None:  # new(): the declared type
            if declared is None or declared.name == "var":
                self.fail("PARSE_ERROR", "new() demande un type déclaré.", value)
            value.__dict__["type"] = declared
        if value.kind == "array_init" and value.get("implicit") and declared is not None and declared.name != "var":
            value.__dict__["type"] = declared
        return value

    def array_initializer(self) -> N:
        start = self.expect("{")
        items = []
        while not self.at("}"):
            if self.at("{"):
                items.append(self.array_initializer())
            else:
                items.append(self.expression())
            if not self.accept(","):
                break
        self.expect("}")
        return N("array_init", start, items=items, type=None)

    def statement(self) -> N:
        token = self.tok
        value = token.value if token.kind in ("keyword", "op") else ""
        if value == "{":
            return self.block()
        if value == ";":
            self.advance()
            return N("empty", token)
        if token.kind == "ident" and self.at(":", 1):
            self.fail("LABEL_UNSUPPORTED", "Les étiquettes (et goto) ne sont pas prises en charge.")
        if value == "if":
            self.advance()
            self.expect("(")
            test = self.expression()
            self.expect(")")
            then = self.embedded()
            other = self.embedded() if self.accept("else") else None
            return N("if", token, test=test, then=then, other=other)
        if value == "while":
            self.advance()
            self.expect("(")
            test = self.expression()
            self.expect(")")
            return N("while", token, test=test, body=self.embedded())
        if value == "do":
            self.advance()
            body = self.embedded()
            self.expect("while")
            self.expect("(")
            test = self.expression()
            self.expect(")")
            self.expect(";")
            return N("do", token, test=test, body=body)
        if value == "for":
            return self.for_statement()
        if value == "foreach":
            return self.foreach_statement()
        if value == "switch":
            return self.switch_statement()
        if value == "return":
            self.advance()
            result = None if self.at(";") else self.expression()
            self.expect(";")
            return N("return", token, value=result)
        if value in ("break", "continue"):
            self.advance()
            self.expect(";")
            return N(value, token, label=None)
        if value == "throw":
            self.advance()
            if self.accept(";"):
                return N("rethrow", token)
            thrown = self.expression()
            self.expect(";")
            return N("throw", token, value=thrown)
        if value == "try":
            return self.try_statement()
        if value == "goto":
            self.fail("GOTO_UNSUPPORTED", "goto n'est pas pris en charge.")
        if value == "lock":
            self.fail("THREADS_UNSUPPORTED", "lock (fils d'exécution) n'est pas pris en charge.")
        if value in ("unsafe", "fixed"):
            self.fail("UNSAFE_UNSUPPORTED", "Le code unsafe n'est pas pris en charge.")
        if value == "checked" and self.at("{", 1):
            self.fail("CHECKED_UNSUPPORTED", "Les blocs checked (dépassements vérifiés) ne sont pas pris en charge.")
        if value == "unchecked" and self.at("{", 1):
            self.advance()
            return self.block()
        if value == "using":
            self.fail("USING_UNSUPPORTED", "L'instruction using (libération de ressources) n'est pas prise en charge.")
        if self.word("yield") and (self.at("return", 1) or self.at("break", 1)):
            self.fail("ITERATOR_UNSUPPORTED", "Les itérateurs (yield) ne sont pas pris en charge.")
        if self.word("await"):
            self.fail("ASYNC_UNSUPPORTED", "await n'est pas pris en charge.")
        if value in ("else", "case", "default", "catch", "finally"):
            self.fail("PARSE_ERROR", f"'{value}' inattendu.")
        expr = self.expression()
        self.expect(";")
        return N("expr", token, expr=expr)

    def embedded(self) -> N:
        """The body of if, while, for...: a declaration there is an error in C#."""
        if self.is_declaration() and not self.at("{"):
            self.fail("PARSE_ERROR", "Une déclaration ne peut pas être le corps d'une instruction : ajoutez des accolades.")
        return self.statement()

    def for_statement(self) -> N:
        token = self.advance()
        self.expect("(")
        if self.is_declaration():
            init = self.local_declaration()
        else:
            init = []
            while not self.at(";"):
                start = self.tok
                init.append(N("expr", start, expr=self.expression()))
                if not self.accept(","):
                    break
        self.expect(";")
        test = None if self.at(";") else self.expression()
        self.expect(";")
        update = []
        while not self.at(")"):
            start = self.tok
            update.append(N("expr", start, expr=self.expression()))
            if not self.accept(","):
                break
        self.expect(")")
        return N("for", token, init=init, test=test, update=update, body=self.embedded())

    def foreach_statement(self) -> N:
        token = self.advance()
        self.expect("(")
        if self.word("var") and self.at("(", 1) or self.at("("):
            self.fail("TUPLE_UNSUPPORTED", "La déconstruction dans foreach n'est pas prise en charge.")
        if self.at("ref"):
            self.fail("REF_PARAMETER_UNSUPPORTED", "foreach (ref ...) n'est pas pris en charge.")
        if self.word("var") and self.peek().kind == "ident":
            vtoken = self.advance()
            vtype = TypeRef("var", (), 0, vtoken)
        else:
            vtype = self.type_ref()
        name = self.ident()
        self.expect("in")
        iterable = self.expression()
        self.expect(")")
        return N("foreach", token, name=name.value, type=vtype, iterable=iterable, final=True, body=self.embedded())

    def try_statement(self) -> N:
        token = self.advance()
        body = self.block()
        catches = []
        while self.at("catch"):
            at = self.advance()
            types: list[TypeRef] = []
            name = None
            if self.accept("("):
                types.append(self.type_ref())
                if self.tok.kind == "ident":
                    name = self.advance().value
                self.expect(")")
            else:
                types.append(TypeRef("Exception", (), 0, at))
            if self.word("when"):
                self.fail("EXCEPTION_FILTER_UNSUPPORTED", "Les filtres d'exception (catch ... when) ne sont pas pris en charge.")
            catches.append(N("catch", at, types=types, name=name, body=self.block()))
        final = self.block() if self.accept("finally") else None
        if not catches and final is None:
            self.fail("PARSE_ERROR", "try sans catch ni finally.", token)
        return N("try", token, body=body, catches=catches, final=final)

    def switch_statement(self) -> N:
        token = self.advance()
        self.expect("(")
        subject = self.expression()
        self.expect(")")
        self.expect("{")
        cases: list[N] = []
        while not self.at("}"):
            at = self.tok
            labels: list[N] | None
            if self.at("default") and self.at(":", 1):
                self.advance()
                labels = None
            elif self.accept("case"):
                labels = self.case_pattern()
                if self.word("when"):
                    self.fail("PATTERN_UNSUPPORTED", "Les gardes (case ... when) ne sont pas prises en charge.")
            else:
                self.fail("PARSE_ERROR", f"case ou default attendu, trouvé '{self.tok.value}'.")
            self.expect(":")
            body: list[N] = []
            while not (self.at("case") or self.at("default") and self.at(":", 1) or self.at("}")):
                if self.tok.kind == "eof":
                    self.fail("PARSE_ERROR", "'}' attendu à la fin du switch.")
                if self.at("goto"):
                    self.fail("GOTO_UNSUPPORTED", "goto case n'est pas pris en charge.")
                body.extend(self.block_statement())
            cases.append(N("case", at, labels=labels, body=body, arrow=None))
        self.expect("}")
        return N("switch", token, subject=subject, cases=cases, arrow=False, expression=False)

    def case_pattern(self) -> list[N]:
        """The constants of a case or of an arm of a switch expression: `1`, `'a' or 'b'`, a named constant."""
        labels = []
        while True:
            token = self.tok
            if token.kind == "keyword" and token.value == "null":
                self.fail("NULL_UNSUPPORTED", "case null n'est pas pris en charge.")
            if token.kind == "op" and token.value in ("<", ">", "<=", ">=", "(", "[", "{") or self.word("not") or \
                    token.kind == "keyword" and token.value in ("is",):
                self.fail("PATTERN_UNSUPPORTED", "Les motifs (relationnels, not, de liste, de propriété) ne sont pas pris "
                          "en charge : seules les constantes le sont.")
            if self.starts_type() and (self.peek().kind == "ident" and not self.word("or", 1) and not self.word("when", 1)
                                       or token.kind == "keyword" and not self.at(".", 1)):
                self.fail("PATTERN_UNSUPPORTED", "Les motifs de type (case int n) ne sont pas pris en charge.")
            labels.append(self.binary(3))
            if self.word("and"):
                self.fail("PATTERN_UNSUPPORTED", "Les motifs and ne sont pas pris en charge.")
            if not self.word("or"):
                break
            self.advance()
        return labels

    # -- expressions ------------------------------------------------------------------------
    def assignment(self) -> N:
        if self.tok.kind == "ident" and self.at("=>", 1) or self.at("(") and self.lambda_ahead() or self.at("delegate") \
                or self.word("async") and (self.peek().kind == "ident" or self.at("(", 1)):
            self.fail("LAMBDA_UNSUPPORTED", "Les expressions lambda et les délégués ne sont pas pris en charge.")
        left = self.conditional()
        if self.tok.kind == "op" and self.tok.value in _ASSIGN:
            op = self.advance()
            if self.at("{"):
                self.fail("PARSE_ERROR", "Un initialiseur { ... } n'est admis que dans une déclaration.")
            if self.at("ref"):
                self.fail("REF_PARAMETER_UNSUPPORTED", "Les références (ref) ne sont pas prises en charge.")
            right = self.assignment()
            return N("assign", op, op=op.value, target=left, value=right)
        if self.at("??="):
            self.fail("NULL_UNSUPPORTED", "??= ne sert qu'avec null, qui n'est pas pris en charge.")
        return left

    def lambda_ahead(self) -> bool:
        depth, i = 0, self.pos
        while i < len(self.tokens):
            token = self.tokens[i]
            if token.value == "(" and token.kind == "op":
                depth += 1
            elif token.value == ")" and token.kind == "op":
                depth -= 1
                if depth == 0:
                    after = self.tokens[i + 1] if i + 1 < len(self.tokens) else token
                    return after.value == "=>" and after.kind == "op"
            elif token.kind == "eof" or token.value in (";", "{", "}") and token.kind == "op":
                return False
            i += 1
        return False

    def conditional(self) -> N:
        test = self.binary(1)
        if self.at("??"):
            self.fail("NULL_UNSUPPORTED", "?? ne sert qu'avec null, qui n'est pas pris en charge.")
        if self.at("?"):
            at = self.advance()
            if self.at("throw"):
                self.fail("THROW_EXPRESSION_UNSUPPORTED", "throw dans une expression ?: n'est pas pris en charge.")
            then = self.expression()
            self.expect(":")
            if self.at("throw"):
                self.fail("THROW_EXPRESSION_UNSUPPORTED", "throw dans une expression ?: n'est pas pris en charge.")
            if self.tok.kind == "ident" and self.at("=>", 1) or self.at("(") and self.lambda_ahead():
                self.fail("LAMBDA_UNSUPPORTED", "Les expressions lambda ne sont pas prises en charge.")
            other = self.conditional()
            return N("ternary", at, test=test, then=then, other=other)
        return test

    def binary(self, level: int) -> N:
        left = self.unary()
        while self.at("switch"):
            left = self.switch_expression(left)
        if self.at("with"):
            self.fail("RECORD_UNSUPPORTED", "Les expressions with ne sont pas prises en charge.")
        return self.binary_rest(left, level)

    def binary_rest(self, left: N, level: int) -> N:
        while True:
            op = self.shift_op()
            width = 1
            if op is not None:
                width = 1 if op == "<<" else len(op)
            elif self.at(">>>"):
                op = ">>>"
            elif self.tok.kind == "op" and self.tok.value in _BINARY:
                op = self.tok.value
            elif self.at("is") or self.at("as"):
                if level > 7:
                    return left
                self.fail("PATTERN_UNSUPPORTED", f"L'opérateur {self.tok.value} (test de type) n'est pas pris en charge.")
            elif self.at(".."):
                self.fail("RANGE_UNSUPPORTED", "Les intervalles (a..b) ne sont pas pris en charge.")
            else:
                return left
            prec = _BINARY[op]
            if prec < level:
                return left
            at = self.tok
            for _ in range(width):
                self.advance()
            right = self.binary(prec + 1)
            left = N("binary", at, op=op, left=left, right=right)

    def switch_expression(self, subject: N) -> N:
        token = self.advance()  # switch
        self.expect("{")
        cases: list[N] = []
        while not self.at("}"):
            at = self.tok
            labels: list[N] | None
            if self.word("_") or self.tok.kind == "ident" and self.tok.value == "_":
                self.advance()
                labels = None
            else:
                labels = self.case_pattern()
            if self.word("when"):
                self.fail("PATTERN_UNSUPPORTED", "Les gardes (when) ne sont pas prises en charge.")
            self.expect("=>")
            if self.at("throw"):
                start = self.advance()
                body = [N("throw", start, value=self.conditional())]
                kind = "throw"
            else:
                start = self.tok
                body = [N("expr", start, expr=self.expression())]
                kind = "expr"
            cases.append(N("case", at, labels=labels, body=body, arrow=kind))
            if not self.accept(","):
                break
        self.expect("}")
        return N("switch", token, subject=subject, cases=cases, arrow=True, expression=True)

    def cast_ahead(self) -> bool:
        if not self.at("("):
            return False
        nxt = self.peek()
        if nxt.kind == "keyword" and (nxt.value in VALUE_TYPES or nxt.value in _REFERENCE_TYPES or nxt.value in _REFUSED_TYPE_KEYWORDS):
            return True
        if nxt.kind != "ident":
            return False
        saved = self.pos
        try:
            self.advance()
            self.type_ref()
            if not self.at(")"):
                return False
            self.advance()
            token = self.tok
            return token.kind in ("ident", "string", "char", "int", "long", "float", "double", "interp", "vinterp") or \
                token.kind == "keyword" and token.value in ("this", "new", "true", "false", "null", "base", "typeof",
                                                            "default", "checked", "unchecked") or \
                token.kind == "op" and token.value in ("(", "!", "~")
        except ParseFailure:
            return False
        finally:
            self.pos = saved

    def unary(self) -> N:
        token = self.tok
        if token.kind == "op" and token.value == "^":
            self.fail("RANGE_UNSUPPORTED", "Les indices depuis la fin (^1) ne sont pas pris en charge.")
        if token.kind == "op" and token.value in ("&", "*"):
            self.fail("UNSAFE_UNSUPPORTED", "Les pointeurs ne sont pas pris en charge.")
        if self.word("await"):
            self.fail("ASYNC_UNSUPPORTED", "await n'est pas pris en charge.")
        if token.kind == "op" and token.value in ("+", "-", "!", "~"):
            self.advance()
            return N("unary", token, op=token.value, operand=self.unary())
        if token.kind == "op" and token.value in ("++", "--"):
            self.advance()
            return N("prefix", token, op=token.value, operand=self.unary())
        if self.cast_ahead():
            self.advance()
            ctype = self.type_ref()
            self.expect(")")
            return N("cast", token, type=ctype, operand=self.unary())
        return self.postfix()

    def arguments(self) -> list[N]:
        self.expect("(")
        args: list[N] = []
        if self.accept(")"):
            return args
        while True:
            if self.tok.kind == "keyword" and self.tok.value in ("ref", "out", "in"):
                self.fail("REF_PARAMETER_UNSUPPORTED", f"Les arguments {self.tok.value} ne sont pas pris en charge.")
            if self.tok.kind == "ident" and self.at(":", 1):
                self.fail("NAMED_ARGUMENT_UNSUPPORTED", "Les arguments nommés (nom: valeur) ne sont pas pris en charge.")
            args.append(self.expression())
            if not self.accept(","):
                break
        self.expect(")")
        return args

    def postfix(self) -> N:
        node = self.primary()
        while True:
            token = self.tok
            if self.at("?.") or self.at("?["):
                self.fail("NULL_UNSUPPORTED", "?. et ?[ ne servent qu'avec null, qui n'est pas pris en charge.")
            if self.at("!") and self.peek().kind == "op" and self.peek().value in (".", ";", ")", ",", "]", "["):
                self.fail("NULL_UNSUPPORTED", "L'opérateur ! (non null) n'est pas pris en charge.")
            if self.at("."):
                self.advance()
                name = self.ident()
                if self.at("<") and self.generic_ahead_here():
                    self.fail("GENERICS_UNSUPPORTED", "Les méthodes génériques (x.F<T>()) ne sont pas prises en charge.")
                if self.at("("):
                    value = "toString" if name.value == "ToString" else name.value
                    node = N("call", name, target=node, name=value, args=self.arguments())
                else:
                    node = N("field", name, target=node, name=name.value)
                continue
            if self.at("::"):
                self.fail("UNSUPPORTED_CONSTRUCT", ":: n'est pas pris en charge.")
            if self.at("["):
                self.advance()
                if self.at("^") or self.at(".."):
                    self.fail("RANGE_UNSUPPORTED", "Les indices depuis la fin et les intervalles ne sont pas pris en charge.")
                index = self.expression()
                if self.at(","):
                    self.fail("MULTIDIM_UNSUPPORTED", "Les tableaux à plusieurs dimensions (a[i, j]) ne sont pas pris en charge.")
                if self.at(".."):
                    self.fail("RANGE_UNSUPPORTED", "Les intervalles (a[1..3]) ne sont pas pris en charge.")
                self.expect("]")
                node = N("index", token, target=node, index=index)
                continue
            if token.kind == "op" and token.value in ("++", "--"):
                self.advance()
                node = N("postfix", token, op=token.value, operand=node)
                continue
            return node

    def generic_ahead_here(self) -> bool:
        """At `<` after a name: `<T>(` is a generic call."""
        saved = self.pos
        try:
            self.type_args()
            return self.at("(")
        except ParseFailure:
            return False
        finally:
            self.pos = saved

    def primary(self) -> N:
        token = self.tok
        kind = token.kind
        if kind in _LITERALS:
            self.advance()
            return N("literal", token, type=kind, value=token.value)
        if kind in ("interp", "vinterp"):
            self.advance()
            return self.interpolated(token)
        if kind == "keyword":
            value = token.value
            if value in ("true", "false"):
                self.advance()
                return N("literal", token, type="boolean", value=value)
            if value == "null":
                self.advance()
                return N("null", token)
            if value == "this":
                self.advance()
                if self.at("("):
                    self.fail("PARSE_ERROR", "this(...) ne s'écrit qu'après la liste des paramètres d'un constructeur.")
                return N("this", token)
            if value == "base":
                self.fail("INHERITANCE_UNSUPPORTED", "base.Membre (membre hérité) n'est pas pris en charge.", token)
            if value == "new":
                return self.creator()
            if value in VALUE_TYPES or value in _REFERENCE_TYPES:
                self.advance()
                if not self.at("."):
                    self.fail("PARSE_ERROR", f"Expression attendue, trouvé le type '{value}'.", token)
                return N("name", token, name=value)
            if value in _REFUSED_TYPE_KEYWORDS:
                code, message = _REFUSED_TYPE_KEYWORDS[value]
                self.fail(code, message)
            if value in ("typeof", "sizeof"):
                self.fail("REFLECTION_UNSUPPORTED", f"{value} n'est pas pris en charge.")
            if value == "default":
                self.fail("DEFAULT_UNSUPPORTED", "default (valeur par défaut d'un type) n'est pas pris en charge.")
            if value == "checked":
                self.fail("CHECKED_UNSUPPORTED", "checked(...) (dépassements vérifiés) n'est pas pris en charge.")
            if value == "unchecked":
                self.advance()
                self.expect("(")
                inner = self.expression()
                self.expect(")")
                return N("paren", token, inner=inner)
            if value == "stackalloc":
                self.fail("UNSAFE_UNSUPPORTED", "stackalloc n'est pas pris en charge.")
            if value == "delegate":
                self.fail("LAMBDA_UNSUPPORTED", "Les délégués anonymes ne sont pas pris en charge.")
            if value == "throw":
                self.fail("THROW_EXPRESSION_UNSUPPORTED", "throw n'est admis comme expression que dans une branche d'une "
                          "expression switch.")
            if value == "switch":
                self.fail("PARSE_ERROR", "switch attendu après une valeur (x switch { ... }).")
            self.fail("PARSE_ERROR", f"Expression attendue, trouvé le mot-clé '{value}'.")
        if kind == "ident":
            if token.value == "nameof" and self.at("(", 1):
                self.advance()
                self.expect("(")
                name, _ = self.qualified()
                self.expect(")")
                return N("literal", token, type="string", value=name.rsplit(".", 1)[-1])
            if self.generic_ahead():
                self.fail("GENERICS_UNSUPPORTED", f"Les appels génériques ({token.value}<...>) ne sont pas pris en charge.")
            self.advance()
            if self.at("("):
                return N("call", token, target=None, name=token.value, args=self.arguments())
            return N("name", token, name=token.value)
        if self.at("("):
            if self.at(")", 1) or self.tuple_ahead():
                self.fail("TUPLE_UNSUPPORTED", "Les tuples ne sont pas pris en charge.")
            self.advance()
            inner = self.expression()
            self.expect(")")
            return N("paren", token, inner=inner)
        if self.at("["):
            self.fail("COLLECTION_EXPRESSION_UNSUPPORTED", "Les expressions de collection ([1, 2, 3]) ne sont pas prises en "
                      "charge : écrivez new[] { ... } ou new List<int> { ... }.")
        self.fail("PARSE_ERROR", f"Expression attendue, trouvé '{token.value or 'fin du fichier'}'.")

    def tuple_ahead(self) -> bool:
        """`(a, b)`: a tuple (a comma at the top level of the parentheses)."""
        depth, i = 0, self.pos
        while i < len(self.tokens):
            token = self.tokens[i]
            if token.kind == "op" and token.value in ("(", "[", "{"):
                depth += 1
            elif token.kind == "op" and token.value in (")", "]", "}"):
                depth -= 1
                if depth == 0:
                    return False
            elif token.kind == "op" and token.value == "," and depth == 1:
                return True
            elif token.kind == "eof" or token.kind == "op" and token.value == ";":
                return False
            i += 1
        return False

    def creator(self) -> N:
        token = self.advance()  # new
        if self.at("("):  # new(): its type is the declared one (var_initializer)
            args = self.arguments()
            items = self.collection_items() if self.at("{") else None
            return N("new", token, type=None, args=args, items=items)
        if self.at("["):  # new[] { ... }: an array of the type of its elements
            self.advance()
            if not self.at("]"):
                self.fail("MULTIDIM_UNSUPPORTED", "new[,] n'est pas pris en charge.")
            self.advance()
            init = self.array_initializer()
            init.__dict__["implicit"] = True
            return init
        if self.at("{"):
            self.fail("ANONYMOUS_CLASS_UNSUPPORTED", "Les types anonymes (new { ... }) ne sont pas pris en charge.")
        if self.tok.kind == "keyword" and self.tok.value in _REFUSED_TYPE_KEYWORDS:
            code, message = _REFUSED_TYPE_KEYWORDS[self.tok.value]
            self.fail(code, message)
        if self.tok.kind == "keyword" and (self.tok.value in VALUE_TYPES or self.tok.value in _REFERENCE_TYPES):
            first = self.advance()
            base = TypeRef(VALUE_TYPES.get(first.value) or _REFERENCE_TYPES[first.value], (), 0, first)
        else:
            name, first = self.qualified()
            simple = name.removeprefix("System.")
            if simple in _REFUSED_TYPE_NAMES:
                code, message = _REFUSED_TYPE_NAMES[simple]
                self.fail(code, message, first)
            base = TypeRef(_SYSTEM_NAMES.get(simple, name), self.type_args(), 0, first)
        if self.at("?"):
            self.fail("NULL_UNSUPPORTED", "Les types annulables (T?) ne sont pas pris en charge.")
        if self.at("["):
            dims: list[N | None] = []
            while self.at("["):
                self.advance()
                if self.at("]"):
                    self.advance()
                    dims.append(None)
                else:
                    dims.append(self.expression())
                    if self.at(","):
                        self.fail("MULTIDIM_UNSUPPORTED", "Les tableaux à plusieurs dimensions (new int[2, 3]) ne sont pas "
                                  "pris en charge.")
                    self.expect("]")
            if None in dims and any(d is not None for d in dims[dims.index(None):]):
                self.fail("PARSE_ERROR", "Dimensions de tableau mal formées.")
            atype = TypeRef(base.name, base.args, len(dims), base.token)
            if dims[0] is None:
                if not self.at("{"):
                    self.fail("PARSE_ERROR", "Taille ou initialiseur de tableau attendu.")
                init = self.array_initializer()
                init.__dict__["type"] = atype
                return init
            if self.at("{"):
                self.fail("ARRAY_UNSUPPORTED", "new T[n] { ... } (taille et éléments) n'est pas pris en charge : écrivez "
                          "new T[] { ... }.")
            return N("new_array", token, type=atype, dims=dims)
        if base.name in VALUE_TYPES.values():
            self.fail("PARSE_ERROR", "Un type valeur ne s'instancie pas avec new dans le sous-ensemble.", token)
        items = None
        args = []
        if self.at("("):
            args = self.arguments()
        elif not self.at("{"):
            self.fail("PARSE_ERROR", "'(' attendu après le type de new.")
        if self.at("{"):  # a collection initializer: new List<int> { 1, 2 }
            items = self.collection_items()
        return N("new", token, type=base, args=args, items=items)

    def collection_items(self) -> list[N]:
        self.expect("{")
        items = []
        while not self.at("}"):
            if self.at("{") or self.tok.kind == "ident" and self.at("=", 1) or self.at("["):
                self.fail("OBJECT_INITIALIZER_UNSUPPORTED", "Les initialiseurs d'objets ({ X = ... }) ne sont pas pris "
                          "en charge.")
            items.append(self.expression())
            if not self.accept(","):
                break
        self.expect("}")
        return items

    # -- interpolated strings --------------------------------------------------------------
    def interpolated(self, token: Token) -> N:
        """$"text {expr,align:format} text": text pieces and holes, in order."""
        body = token.value
        verbatim = token.kind == "vinterp"
        parts: list[object] = []
        text: list[str] = []
        i = 0
        n = len(body)
        while i < n:
            c = body[i]
            if c in "{}" and body.startswith(c * 2, i):
                text.append(c)
                i += 2
                continue
            if c == "}":
                self.fail("PARSE_ERROR", "'}' isolé dans une chaîne interpolée : écrivez }}.", token)
            if c == "{":
                end = _hole_end(body, i + 1)
                if end < 0:
                    self.fail("PARSE_ERROR", "Trou non fermé dans une chaîne interpolée.", token)
                if text:
                    parts.append(self.text_piece("".join(text), verbatim, token))
                    text = []
                parts.append(self.hole(body[i + 1:end], token))
                i = end + 1
                continue
            if c == '"' and verbatim and body.startswith('""', i):
                text.append('"')
                i += 2
                continue
            if c == "\\" and not verbatim and i + 1 < n:
                text.append(body[i:i + 2])
                i += 2
                continue
            text.append(c)
            i += 1
        if text:
            parts.append(self.text_piece("".join(text), verbatim, token))
        return N("interp", token, parts=parts)

    def text_piece(self, raw: str, verbatim: bool, token: Token) -> str:
        if verbatim:
            return _utf16(raw)
        try:
            return _utf16(unescape(raw, token.line, token.col))
        except LexError as exc:
            self.fail("PARSE_ERROR", exc.message, token)

    def hole(self, text: str, token: Token) -> tuple[N, N | None, str | None]:
        """`expr`, `expr,align`, `expr:format`, `expr,align:format`."""
        cut = _top_level(text, ":")
        fmt = None
        if cut >= 0:
            fmt = text[cut + 1:]
            text = text[:cut]
        comma = _top_level(text, ",")
        align_text = None
        if comma >= 0:
            align_text = text[comma + 1:]
            text = text[:comma]
        try:
            tokens, _ = tokenize(text)
        except LexError as exc:
            self.fail("PARSE_ERROR", f"Dans une chaîne interpolée : {exc.message}", token)
        tokens = [Token(t.kind, t.value, token.line, token.col, t.joined) for t in tokens]
        sub = CsParser(tokens)
        if sub.tok.kind == "eof":
            self.fail("PARSE_ERROR", "Trou vide dans une chaîne interpolée.", token)
        value = sub.expression()
        if sub.tok.kind != "eof":
            sub.fail("PARSE_ERROR", f"Fin du trou attendue, trouvé '{sub.tok.value}'.")
        align = None
        if align_text is not None:
            try:
                atokens, _ = tokenize(align_text)
            except LexError as exc:
                self.fail("PARSE_ERROR", f"Dans une chaîne interpolée : {exc.message}", token)
            atokens = [Token(t.kind, t.value, token.line, token.col, t.joined) for t in atokens]
            asub = CsParser(atokens)
            align = asub.expression()
            if asub.tok.kind != "eof":
                asub.fail("PARSE_ERROR", "Largeur d'alignement invalide.")
        return value, align, fmt


def _hole_end(body: str, start: int) -> int:
    """Index of the `}` that closes a hole, strings and nested braces skipped."""
    depth = 1
    i = start
    while i < len(body):
        c = body[i]
        if c in "\"'":
            j = i + 1
            while j < len(body) and body[j] != c:
                j += 2 if body[j] == "\\" else 1
            i = j + 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _top_level(text: str, char: str) -> int:
    """The first `char` outside parentheses, brackets, braces and literals (C# ends a hole's expression there)."""
    depth = 0
    i = 0
    while i < len(text):
        c = text[i]
        if c in "\"'":
            j = i + 1
            while j < len(text) and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            i = j + 1
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "?" and char == ":" and depth == 0:
            return -1  # a ?: at the top level must be in parentheses in C#
        elif c == char and depth == 0:
            if char == ":" and text[i:i + 2] == "::":
                i += 2
                continue
            return i
        i += 1
    return -1


def _top_level_return(statements: list[N]) -> bool:
    """Whether the top-level statements return a value (`return 0;`): Main then returns an int."""
    found = False

    def walk(node: object) -> None:
        nonlocal found
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, N):
            if node.kind == "return" and node.get("value") is not None:
                found = True
            for value in node.__dict__.values():
                if isinstance(value, (N, list)):
                    walk(value)

    walk(statements)
    return found


def parse(tokens: list[Token]) -> N:
    return CsParser(tokens).unit()
