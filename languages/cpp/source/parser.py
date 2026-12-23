"""Syntax of the C++ subset: the C parser, with the forms of C++ that the subset accepts.

Added to C: references (T&, const T&) on parameters, `auto`, `using namespace std;`, names
qualified by `std::`, std::vector<T>, structures and classes with fields, methods and one
constructor, member access, range-based for, brace and parenthesis initialization, default
arguments, static_cast. Every other C++ construction stops the parse with the code that names it.
"""

from __future__ import annotations

from .._shared import AUTO
from languages.c.lexer import Token
from languages.c.parser import _QUALIFIERS, _REFUSED_TYPES, STANDARD_TYPES, TYPE_WORDS, N, Parser, _combine
from languages.c.types import CType

# Types of namespace std the subset knows, besides std::vector.
STD_TYPES = {
    "size_t": ("usize", "cstddef"), "int8_t": ("i8", "cstdint"), "uint8_t": ("u8", "cstdint"), "int16_t": ("i16", "cstdint"),
    "uint16_t": ("u16", "cstdint"), "int32_t": ("i32", "cstdint"), "uint32_t": ("u32", "cstdint"), "int64_t": ("i64", "cstdint"),
    "uint64_t": ("u64", "cstdint"),
}
_REFUSED_STD_TYPES = {
    "string": ("STRING_UNSUPPORTED", "std::string n'est pas encore pris en charge."),
    "map": ("CONTAINER_UNSUPPORTED", "std::map n'est pas pris en charge (seul std::vector l'est)."),
    "unordered_map": ("CONTAINER_UNSUPPORTED", "std::unordered_map n'est pas pris en charge (seul std::vector l'est)."),
    "set": ("CONTAINER_UNSUPPORTED", "std::set n'est pas pris en charge (seul std::vector l'est)."),
    "array": ("CONTAINER_UNSUPPORTED", "std::array n'est pas pris en charge (seul std::vector l'est)."),
    "pair": ("CONTAINER_UNSUPPORTED", "std::pair n'est pas pris en charge."),
    "unique_ptr": ("POINTER_UNSUPPORTED", "Les pointeurs intelligents ne sont pas pris en charge."),
    "shared_ptr": ("POINTER_UNSUPPORTED", "Les pointeurs intelligents ne sont pas pris en charge."),
}
_REFUSED_WORDS = {
    "namespace": ("NAMESPACE_UNSUPPORTED", "Les espaces de noms (namespace) ne sont pas pris en charge."),
    "template": ("TEMPLATE_UNSUPPORTED", "Les modèles (template) ne sont pas pris en charge."),
    "typename": ("TEMPLATE_UNSUPPORTED", "Les modèles (template) ne sont pas pris en charge."),
    "try": ("EXCEPTION_UNSUPPORTED", "Les exceptions (try, catch, throw) ne sont pas prises en charge."),
    "catch": ("EXCEPTION_UNSUPPORTED", "Les exceptions (try, catch, throw) ne sont pas prises en charge."),
    "throw": ("EXCEPTION_UNSUPPORTED", "Les exceptions (try, catch, throw) ne sont pas prises en charge."),
    "new": ("POINTER_UNSUPPORTED", "new et delete ne sont pas pris en charge : pas de pointeurs."),
    "delete": ("POINTER_UNSUPPORTED", "new et delete ne sont pas pris en charge : pas de pointeurs."),
    "nullptr": ("POINTER_UNSUPPORTED", "nullptr est un pointeur : non pris en charge."),
    "virtual": ("VIRTUAL_UNSUPPORTED", "Les méthodes virtuelles ne sont pas prises en charge."),
    "friend": ("UNSUPPORTED_CONSTRUCT", "friend n'est pas pris en charge."),
    "operator": ("OPERATOR_OVERLOAD_UNSUPPORTED", "La surcharge d'opérateurs n'est pas prise en charge."),
    "mutable": ("UNSUPPORTED_CONSTRUCT", "mutable n'est pas pris en charge."),
    "thread_local": ("UNSUPPORTED_CONSTRUCT", "thread_local n'est pas pris en charge."),
    "static_assert": ("UNSUPPORTED_CONSTRUCT", "static_assert n'est pas pris en charge."),
    "decltype": ("UNSUPPORTED_CONSTRUCT", "decltype n'est pas pris en charge."),
    "typeid": ("UNSUPPORTED_CONSTRUCT", "typeid n'est pas pris en charge."),
    "asm": ("UNSUPPORTED_CONSTRUCT", "asm n'est pas pris en charge."),
    "concept": ("TEMPLATE_UNSUPPORTED", "Les concepts ne sont pas pris en charge."),
    "requires": ("TEMPLATE_UNSUPPORTED", "Les concepts ne sont pas pris en charge."),
    "co_await": ("UNSUPPORTED_CONSTRUCT", "Les coroutines ne sont pas prises en charge."),
    "co_return": ("UNSUPPORTED_CONSTRUCT", "Les coroutines ne sont pas prises en charge."),
    "co_yield": ("UNSUPPORTED_CONSTRUCT", "Les coroutines ne sont pas prises en charge."),
    "union": ("STRUCT_UNSUPPORTED", "Les unions ne sont pas prises en charge."),
    "enum": ("ENUM_UNSUPPORTED", "Les énumérations (enum) ne sont pas encore prises en charge."),
    "typedef": ("TYPEDEF_UNSUPPORTED", "typedef n'est pas pris en charge."),
    "register": ("UNSUPPORTED_CONSTRUCT", "register n'existe plus en C++17."),
    "volatile": ("UNSUPPORTED_CONSTRUCT", "volatile n'est pas pris en charge."),
    "wchar_t": ("CHAR_UNSUPPORTED", "wchar_t n'est pas pris en charge."),
    "char16_t": ("CHAR_UNSUPPORTED", "char16_t n'est pas pris en charge."),
    "char32_t": ("CHAR_UNSUPPORTED", "char32_t n'est pas pris en charge."),
    "char8_t": ("CHAR_UNSUPPORTED", "char8_t n'est pas pris en charge."),
}
_CASTS = {"const_cast", "reinterpret_cast", "dynamic_cast"}


class CppParser(Parser):
    def __init__(self, tokens: list[Token], types: frozenset[str] = frozenset()) -> None:
        super().__init__(tokens)
        self.struct_names: set[str] = set(types)
        self.unqualified: list[tuple[str, Token]] = []  # std names used without std:: (need `using namespace std;`)
        self.last_ref: str | None = None

    # -- helpers -----------------------------------------------------------------------
    def refuse_word(self, token: Token) -> None:
        if token.kind == "keyword" and token.value in _REFUSED_WORDS:
            code, message = _REFUSED_WORDS[token.value]
            self.fail(code, message, token)

    def close_angle(self) -> None:
        """`>` closing a template argument list; `>>` closes two."""
        if self.at(">>"):
            token = self.tok
            self.tokens[self.pos:self.pos + 1] = [Token("op", ">", token.line, token.col), Token("op", ">", token.line, token.col + 1)]
        self.expect(">")

    def is_std(self, offset: int = 0) -> bool:
        token = self.peek(offset) if offset else self.tok
        nxt = self.peek(offset + 1)
        return token.kind == "ident" and token.value == "std" and nxt.kind == "op" and nxt.value == "::"

    # -- types -------------------------------------------------------------------------
    def starts_type(self, offset: int = 0) -> bool:
        token = self.peek(offset) if offset else self.tok
        if token.kind == "keyword":
            return (token.value in TYPE_WORDS or token.value in _QUALIFIERS or token.value in _REFUSED_TYPES
                    or token.value in ("constexpr", "auto", "struct", "class", "volatile", "register", "mutable", "thread_local",
                                       "wchar_t", "char16_t", "char32_t", "char8_t"))
        if token.kind != "ident":
            return False
        nxt = self.peek(offset + 1)
        if token.value in STANDARD_TYPES:
            return True
        if self.is_std(offset):
            name = self.peek(offset + 2)
            return name.kind == "ident" and (name.value in STD_TYPES or name.value in _REFUSED_STD_TYPES or name.value == "vector")
        if token.value in ("vector",) and nxt.kind == "op" and nxt.value == "<":
            return True
        if token.value in ("string",) and nxt.kind == "ident":
            return True
        if nxt.kind == "ident":
            return True  # `Name x`: a declaration whose type is a name (a structure)
        if token.value in self.struct_names and nxt.kind == "op" and nxt.value in ("&", "&&", "*"):
            return True
        return False

    def specifiers(self, named: bool = False) -> tuple[CType, dict[str, bool], Token]:
        """Declaration specifiers. `named`: a lone identifier is a type name (parameters, template arguments)."""
        first = self.tok
        words: list[str] = []
        flags = {"static": False, "extern": False, "const": False, "inline": False, "constexpr": False}
        found: CType | None = None
        while True:
            token = self.tok
            if token.kind == "keyword":
                self.refuse_word(token)
                if token.value in ("struct", "class") and self.peek().kind == "ident":
                    self.advance()
                    found = self.named_type(self.advance(), found, words, first)
                    continue
                if token.value in _REFUSED_TYPES:
                    code, message = _REFUSED_TYPES[token.value]
                    self.fail(code, message)
                if token.value == "auto":
                    if found is not None or words:
                        self.fail("PARSE_ERROR", "auto ne se combine pas avec un autre type.", token)
                    found = AUTO
                    self.advance()
                    continue
                if token.value == "constexpr":
                    flags["constexpr"] = flags["const"] = True
                    self.advance()
                    continue
                if token.value in ("explicit", "inline"):
                    flags["inline"] = True
                    self.advance()
                    continue
                if token.value in _QUALIFIERS and token.value not in ("auto", "restrict"):
                    if token.value in flags:
                        flags[token.value] = True
                    self.advance()
                    continue
                if token.value in TYPE_WORDS:
                    if found is not None:
                        self.fail("PARSE_ERROR", f"Type invalide : {found.describe()} {token.value}.", token)
                    words.append(token.value)
                    self.advance()
                    continue
                break
            if token.kind != "ident" or words or found is not None:
                break
            if token.value in STANDARD_TYPES:
                self.used_types.add(token.value)
                found = CType(STANDARD_TYPES[token.value][0])
                self.advance()
                continue
            if self.is_std():
                found = self.std_type()
                continue
            if token.value == "vector" and self.peek().kind == "op" and self.peek().value == "<":
                self.unqualified.append(("vector", token))
                self.advance()
                found = self.vector_type()
                continue
            if token.value == "string" and (named or self.peek().kind == "ident"):
                self.fail("STRING_UNSUPPORTED", "std::string n'est pas encore pris en charge.", token)
            nxt = self.peek()
            if token.value in self.struct_names or named or nxt.kind == "ident" or nxt.kind == "op" and nxt.value in ("&", "&&"):
                if nxt.kind == "op" and nxt.value == "::":
                    self.fail("SCOPE_UNSUPPORTED", f"Nom qualifié '{token.value}::...' non pris en charge.", token)
                if nxt.kind == "op" and nxt.value == "<":
                    self.fail("TEMPLATE_UNSUPPORTED", f"Le modèle '{token.value}<...>' n'est pas pris en charge.", token)
                found = self.named_type(self.advance(), found, words, first)
                continue
            break
        if found is not None:
            if found is AUTO and flags["const"]:
                found = CType("auto", const=True)
            elif flags["const"]:
                found = CType(found.name, found.element, found.size, found.size_text, True, tag=found.tag)
            return found, flags, first
        name = _combine(words, first, self)
        return CType(name, const=flags["const"]), flags, first

    def named_type(self, name: Token, found: CType | None, words: list[str], first: Token) -> CType:
        if found is not None or words:
            self.fail("PARSE_ERROR", f"Type invalide avant '{name.value}'.", first)
        return CType("struct", tag=name.value)

    def std_type(self) -> CType:
        self.advance()
        self.advance()
        token = self.ident()
        if self.at("::"):
            self.fail("UNSUPPORTED_LIBRARY", f"std::{token.value}::... n'est pas pris en charge.", token)
        if token.value == "vector":
            return self.vector_type()
        if token.value in STD_TYPES:
            name, header = STD_TYPES[token.value]
            self.used_types.add(f"std::{token.value}")
            return CType(name)
        if token.value in _REFUSED_STD_TYPES:
            code, message = _REFUSED_STD_TYPES[token.value]
            self.fail(code, message, token)
        return self.fail("UNSUPPORTED_LIBRARY", f"Le type std::{token.value} n'est pas pris en charge.", token)

    def vector_type(self) -> CType:
        self.expect("<")
        element, flags, first = self.specifiers(named=True)
        if self.at("*") or self.at("&"):
            self.fail("POINTER_UNSUPPORTED", "Un vecteur de pointeurs ou de références n'est pas pris en charge.")
        if element.const or flags["static"]:
            self.fail("PARSE_ERROR", "std::vector d'éléments const n'est pas valide.", first)
        if element.name in ("void", "auto"):
            self.fail("PARSE_ERROR", f"std::vector<{element.name}> n'est pas valide.", first)
        if self.at(","):
            self.fail("UNSUPPORTED_CONSTRUCT", "Les allocateurs de std::vector ne sont pas pris en charge.")
        self.close_angle()
        if element.name == "bool":
            self.fail("UNSUPPORTED_CONSTRUCT", "std::vector<bool> (une version compacte, aux références particulières) n'est pas pris en charge.", first)
        return CType("vec", element)

    def type_name(self) -> CType:
        base, flags, first = self.specifiers(named=True)
        if flags["static"] or flags["extern"]:
            self.fail("PARSE_ERROR", "Classe de stockage dans un nom de type.", first)
        if self.at("*"):
            self.fail("POINTER_UNSUPPORTED", "Les pointeurs ne sont pas pris en charge.")
        if self.at("&"):
            self.fail("REFERENCE_UNSUPPORTED", "Conversion vers une référence non prise en charge.")
        if self.at("["):
            self.fail("UNSUPPORTED_CONSTRUCT", "Conversion vers un type tableau non prise en charge.")
        return base

    def declarator(self, base: CType) -> tuple[Token, list[N | None]]:
        self.last_ref = None
        if self.at("*"):
            self.fail("POINTER_UNSUPPORTED", "Les pointeurs ne sont pas pris en charge (seuls les tableaux et les références le sont).")
        if self.at("&&"):
            self.fail("REFERENCE_UNSUPPORTED", "Les références rvalue (&&) ne sont pas prises en charge.")
        if self.accept("&"):
            self.last_ref = "const" if base.const else "mut"
            if self.at("("):
                self.fail("REFERENCE_UNSUPPORTED", "Les références vers des tableaux ne sont pas prises en charge.")
        ref = self.last_ref
        if self.at("("):
            self.fail("FUNCTION_POINTER_UNSUPPORTED", "Les déclarateurs entre parenthèses (pointeurs de fonction) ne sont pas pris en charge.")
        if self.at("operator"):
            self.refuse_word(self.tok)
        name, dims = super().declarator(base)
        self.last_ref = ref
        return name, dims

    # -- top level ---------------------------------------------------------------------
    def external(self) -> list[N]:
        token = self.tok
        if self.at("using"):
            self.advance()
            if self.accept("namespace"):
                name = self.ident()
                if name.value != "std" or self.at("::"):
                    self.fail("NAMESPACE_UNSUPPORTED", f"using namespace {name.value} : seul l'espace de noms std est pris en charge.", name)
                self.expect(";")
                return [N("using", token)]
            self.fail("TYPEDEF_UNSUPPORTED", "Les déclarations using (alias de type ou de nom) ne sont pas prises en charge.", token)
        if token.kind == "keyword" and token.value in ("struct", "class") and self.peek().kind == "ident":
            nxt = self.peek(2)
            if nxt.kind == "op" and nxt.value in ("{", ":", ";") or nxt.kind == "ident" and nxt.value == "final":
                return self.struct_definition()
        if token.kind == "keyword" and token.value == "extern" and self.peek().kind == "string":
            self.fail("UNSUPPORTED_CONSTRUCT", 'extern "C" n\'est pas pris en charge.', token)
        self.refuse_word(token)
        if token.kind == "ident" and self.peek().kind == "op" and self.peek().value == "::" and not self.is_std():
            self.fail("METHOD_OUT_OF_LINE", "Une méthode ou un constructeur défini hors de sa structure n'est pas pris en charge : "
                      "écrivez son corps dans la structure.", token)
        if not self.starts_type():
            if token.kind == "ident" and self.peek().kind == "op" and self.peek().value == "(":
                self.fail("PARSE_ERROR", f"Fonction '{token.value}' déclarée sans type de retour.")
            self.fail("PARSE_ERROR", f"Déclaration attendue, trouvé '{token.value}'.")
        base, flags, first = self.specifiers()
        if self.tok.kind == "ident" and self.peek().kind == "op" and self.peek().value == "::":
            self.fail("METHOD_OUT_OF_LINE", "Une méthode définie hors de sa structure n'est pas prise en charge : écrivez son corps dans la structure.")
        name, dims = self.declarator(base)
        ref = self.last_ref
        if self.at("("):
            if dims:
                self.fail("PARSE_ERROR", "Une fonction ne peut pas retourner un tableau.", name)
            if ref:
                self.fail("REFERENCE_UNSUPPORTED", "Une fonction qui retourne une référence n'est pas prise en charge.", name)
            if base.name == "auto":
                self.fail("UNSUPPORTED_CONSTRUCT", "Le type de retour auto n'est pas pris en charge : écrivez le type.", name)
            params, variadic = self.parameters()
            self.function_tail()
            if self.at("{"):
                body = self.block()
                return [N("function", name, name=name.value, ret=base, params=params, body=body, static=flags["static"],
                          variadic=variadic, flags=flags, start=first)]
            self.expect(";")
            return [N("prototype", name, name=name.value, ret=base, params=params, static=flags["static"], variadic=variadic,
                      flags=flags)]
        declarations = [self.finish_declarator(base, flags, name, dims)]
        while self.accept(","):
            other, more = self.declarator(base)
            declarations.append(self.finish_declarator(base, flags, other, more))
        self.expect(";")
        return [N("global", d, decl=d) for d in declarations]

    def function_tail(self) -> None:
        """What may follow the parameters of a function: noexcept is accepted (no exception is thrown)."""
        if self.accept("noexcept"):
            if self.at("("):
                self.fail("UNSUPPORTED_CONSTRUCT", "noexcept(...) n'est pas pris en charge.")
        if self.at("->"):
            self.fail("UNSUPPORTED_CONSTRUCT", "Le type de retour en fin de déclaration (-> T) n'est pas pris en charge.")
        if self.at("="):
            self.fail("UNSUPPORTED_CONSTRUCT", "= default, = delete et = 0 ne sont pas pris en charge.")

    def finish_declarator(self, base: CType, flags: dict[str, bool], name: Token, dims: list[N | None]) -> N:
        ref = self.last_ref
        init: N | None = None
        style = None
        if self.accept("="):
            init, style = self.initializer(), "="
        elif self.at("{"):
            init, style = self.initializer(), "brace"
        elif self.at("("):
            start = self.advance()
            if self.at(")"):
                self.fail("UNSUPPORTED_CONSTRUCT", f"'{name.value}()' déclare une fonction en C++, pas une variable : écrivez {name.value}{{}}.", name)
            args = []
            while True:
                args.append(self.assignment())
                if not self.accept(","):
                    break
            self.expect(")")
            init, style = N("ctor_args", start, args=args), "paren"
        return N("declarator", name, name=name.value, base=base, dims=dims, init=init, flags=flags, style=style, ref=ref)

    def parameters(self) -> tuple[list[N], bool]:
        self.expect("(")
        params: list[N] = []
        if self.at("void") and self.peek().kind == "op" and self.peek().value == ")":
            self.advance()
        if self.accept(")"):
            return params, False  # C++: f() has no parameter
        variadic = False
        while True:
            if self.accept("..."):
                variadic = True
                break
            base, flags, first = self.specifiers(named=True)
            if self.tok.kind == "ident" or self.at("*") or self.at("(") or self.at("&") or self.at("&&"):
                if self.at("&") and self.peek().kind != "ident":
                    self.advance()
                    self.last_ref = "const" if base.const else "mut"
                    name, dims = Token("ident", f"_p{len(params)}", first.line, first.col), list[N | None]()
                else:
                    name, dims = self.declarator(base)
            else:
                name, dims = Token("ident", f"_p{len(params)}", first.line, first.col), []
                self.last_ref = None
            ref = self.last_ref
            default = self.assignment() if self.accept("=") else None
            params.append(N("param", name, name=name.value, base=base, dims=dims, const=flags["const"], ref=ref, default=default))
            if not self.accept(","):
                break
        self.expect(")")
        return params, variadic

    # -- structures --------------------------------------------------------------------
    def struct_definition(self) -> list[N]:
        keyword = self.advance()
        name = self.ident()
        if self.at(";"):
            self.advance()
            return []  # a declaration of the name only
        if self.tok.kind == "ident" and self.tok.value == "final":
            self.advance()
        if self.at(":"):
            self.fail("INHERITANCE_UNSUPPORTED", "L'héritage n'est pas pris en charge.")
        self.struct_names.add(name.value)
        self.expect("{")
        fields: list[N] = []
        methods: list[N] = []
        ctors: list[N] = []
        access = "public" if keyword.value == "struct" else "private"
        while not self.at("}"):
            token = self.tok
            if token.kind == "eof":
                self.fail("PARSE_ERROR", "'}' attendu avant la fin du fichier.")
            if token.kind == "keyword" and token.value in ("public", "private", "protected") and self.peek().kind == "op" and self.peek().value == ":":
                access = token.value
                self.advance()
                self.advance()
                continue
            if self.accept(";"):
                continue
            if self.at("~"):
                self.fail("DESTRUCTOR_UNSUPPORTED", "Les destructeurs ne sont pas pris en charge.")
            if self.at("static"):
                self.fail("STATIC_MEMBER_UNSUPPORTED", "Les membres static ne sont pas pris en charge.")
            if token.kind == "keyword" and token.value in ("struct", "class", "enum", "union", "using", "typedef"):
                self.fail("NESTED_TYPE_UNSUPPORTED", "Les types imbriqués et les alias dans une structure ne sont pas pris en charge.")
            self.refuse_word(token)
            if self.at("explicit"):
                self.advance()
            if self.tok.kind == "ident" and self.tok.value == name.value and self.peek().kind == "op" and self.peek().value == "(":
                ctors.append(self.constructor(access))
                continue
            base, flags, first = self.specifiers(named=True)
            if self.at("operator"):
                self.refuse_word(self.tok)
            member, dims = self.declarator(base)
            ref = self.last_ref
            if self.at("("):
                if ref:
                    self.fail("REFERENCE_UNSUPPORTED", "Une méthode qui retourne une référence n'est pas prise en charge.", member)
                params, variadic = self.parameters()
                const = self.accept("const")
                if self.at("&") or self.at("&&"):
                    self.fail("UNSUPPORTED_CONSTRUCT", "Les qualificatifs & et && de méthode ne sont pas pris en charge.")
                while self.tok.kind == "ident" and self.tok.value in ("override", "final"):
                    self.fail("VIRTUAL_UNSUPPORTED", "Les méthodes virtuelles ne sont pas prises en charge.")
                self.function_tail()
                if not self.at("{"):
                    self.fail("METHOD_OUT_OF_LINE", f"La méthode '{member.value}' est déclarée sans corps : écrivez son corps dans la structure.", member)
                body = self.block()
                methods.append(N("method", member, name=member.value, ret=base, params=params, body=body, const=const,
                                 variadic=variadic, access=access, flags=flags, start=first, static=False))
                continue
            if flags["static"] or flags["extern"]:
                self.fail("STATIC_MEMBER_UNSUPPORTED", "Les membres static ne sont pas pris en charge.", first)
            fields.append(self.field(base, flags, member, dims, access))
            while self.accept(","):
                other, more = self.declarator(base)
                fields.append(self.field(base, flags, other, more, access))
            self.expect(";")
        self.expect("}")
        if not self.at(";"):
            self.fail("UNSUPPORTED_CONSTRUCT", "Déclarer une variable avec la définition d'une structure n'est pas pris en charge.")
        self.expect(";")
        return [N("struct", name, name=name.value, fields=fields, methods=methods, ctors=ctors, keyword=keyword.value)]

    def field(self, base: CType, flags: dict[str, bool], name: Token, dims: list[N | None], access: str) -> N:
        if self.last_ref:
            self.fail("REFERENCE_UNSUPPORTED", "Un champ de type référence n'est pas pris en charge.", name)
        if base.name == "auto":
            self.fail("PARSE_ERROR", "Un champ ne peut pas être déclaré auto.", name)
        if self.at("("):
            self.fail("PARSE_ERROR", "Initialisation d'un champ entre parenthèses.", name)
        declarator = self.finish_declarator(base, flags, name, dims)
        setattr(declarator, "access", access)  # a field of the node, like the others
        return declarator

    def constructor(self, access: str) -> N:
        token = self.advance()
        params, variadic = self.parameters()
        inits: list[N] = []
        if self.accept(":"):
            while True:
                member = self.ident()
                if self.at("{"):
                    value = self.initializer()
                    inits.append(N("member_init", member, name=member.value, args=value.items, brace=True))
                else:
                    self.expect("(")
                    args: list[N] = []
                    while not self.at(")"):
                        args.append(self.assignment())
                        if not self.accept(","):
                            break
                    self.expect(")")
                    inits.append(N("member_init", member, name=member.value, args=args, brace=False))
                if not self.accept(","):
                    break
        self.function_tail()
        if not self.at("{"):
            self.fail("METHOD_OUT_OF_LINE", "Le constructeur est déclaré sans corps : écrivez son corps dans la structure.", token)
        body = self.block()
        return N("ctor", token, params=params, inits=inits, body=body, access=access, variadic=variadic)

    # -- statements --------------------------------------------------------------------
    def statement(self) -> N:
        token = self.tok
        if token.kind == "keyword":
            self.refuse_word(token)
            if token.value == "using":
                self.fail("UNSUPPORTED_CONSTRUCT", "using dans une fonction n'est pas pris en charge : placez using namespace std; en tête de fichier.")
            if token.value == "for":
                return self.for_statement()
        return super().statement()

    def for_statement(self) -> N:
        token = self.advance()
        self.expect("(")
        init: N | None = None
        if self.starts_type():
            base, flags, first = self.specifiers()
            name, dims = self.declarator(base)
            if self.at(":"):
                self.advance()
                iterable = self.expression()
                self.expect(")")
                return N("range_for", token, base=base, ref=self.last_ref, name=name.value, at_name=name, flags=flags, dims=dims,
                         iterable=iterable, body=self.statement())
            declarators = [self.finish_declarator(base, flags, name, dims)]
            while self.accept(","):
                other, more = self.declarator(base)
                declarators.append(self.finish_declarator(base, flags, other, more))
            self.expect(";")
            init = N("decl", first, declarators=declarators)
        else:
            if not self.at(";"):
                init = N("expr", self.tok, expr=self.expression())
            self.expect(";")
        test: N | None = None if self.at(";") else self.expression()
        self.expect(";")
        update = None if self.at(")") else self.expression()
        self.expect(")")
        return N("for", token, init=init, cond=test, update=update, body=self.statement())

    def declaration(self) -> N:
        base, flags, first = self.specifiers()
        if flags["static"]:
            self.fail("STATIC_LOCAL_UNSUPPORTED", "Les variables locales static (qui gardent leur valeur entre deux appels) ne sont pas prises en charge.", first)
        if flags["extern"]:
            self.fail("UNSUPPORTED_CONSTRUCT", "Les déclarations extern locales ne sont pas prises en charge.", first)
        declarators = []
        while True:
            name, dims = self.declarator(base)
            declarators.append(self.finish_declarator(base, flags, name, dims))
            if not self.accept(","):
                break
        self.expect(";")
        return N("decl", first, declarators=declarators)

    # -- expressions -------------------------------------------------------------------
    def assignment(self) -> N:
        if self.at("{"):
            return self.initializer()
        return super().assignment()

    def unary(self) -> N:
        token = self.tok
        if token.kind == "keyword":
            self.refuse_word(token)
        return super().unary()

    def postfix(self) -> N:
        expr = self.primary()
        while True:
            token = self.tok
            if token.kind != "op":
                return expr
            if token.value == ".":
                self.advance()
                name = self.ident()
                expr = N("member", token, base=expr, name=name.value)
            elif token.value == "->":
                if expr.kind != "this":
                    self.fail("POINTER_UNSUPPORTED", "L'opérateur -> n'est pris en charge qu'après this : pas de pointeurs.")
                self.advance()
                name = self.ident()
                expr = N("member", token, base=expr, name=name.value)
            elif token.value == "[":
                self.advance()
                index = self.expression()
                self.expect("]")
                expr = N("index", token, base=expr, index=index)
            elif token.value == "(":
                self.advance()
                args: list[N] = []
                while not self.at(")"):
                    args.append(self.assignment())
                    if not self.accept(","):
                        break
                self.expect(")")
                expr = N("call", token, callee=expr, args=args)
            elif token.value in ("++", "--"):
                self.advance()
                expr = N("postfix", token, op=token.value, operand=expr)
            else:
                return expr

    def construct_args(self, token: Token, ctype: CType) -> N:
        """`T(args)` or `T{args}`: a value of type T built from its arguments."""
        if self.at("{"):
            items = self.initializer().items
            return N("construct", token, ctype=ctype, args=items, brace=True)
        self.expect("(")
        args: list[N] = []
        while not self.at(")"):
            args.append(self.assignment())
            if not self.accept(","):
                break
        self.expect(")")
        return N("construct", token, ctype=ctype, args=args, brace=False)

    def primary(self) -> N:
        token = self.tok
        if token.kind == "keyword":
            self.refuse_word(token)
            if token.value == "this":
                self.advance()
                return N("this", token)
            if token.value == "static_cast":
                self.advance()
                self.expect("<")
                ctype = self.type_name()
                self.close_angle()
                self.expect("(")
                operand = self.expression()
                self.expect(")")
                return N("cast", token, ctype=ctype, operand=operand)
            if token.value in _CASTS:
                self.fail("UNSUPPORTED_CONSTRUCT", f"{token.value} n'est pas pris en charge (static_cast l'est).", token)
            if token.value in ("true", "false"):
                self.advance()
                return N("bool", token, value=token.value == "true")
            if token.value in TYPE_WORDS and token.value != "void":
                # int(x), double{x}: a functional conversion
                ctype, _, _ = self.specifiers()
                return self.construct_args(token, ctype)
        if token.kind == "op" and token.value == "[":
            self.fail("LAMBDA_UNSUPPORTED", "Les fonctions lambda ne sont pas prises en charge.")
        if token.kind == "op" and token.value == "::":
            self.fail("SCOPE_UNSUPPORTED", "Les noms qualifiés par :: seul ne sont pas pris en charge.")
        if token.kind == "ident":
            if self.is_std():
                self.advance()
                self.advance()
                name = self.ident()
                if self.at("::"):
                    self.fail("UNSUPPORTED_LIBRARY", f"std::{name.value}::... n'est pas pris en charge.", name)
                if name.value == "vector":
                    return self.construct_args(token, self.vector_type())
                if name.value in _REFUSED_STD_TYPES:
                    code, message = _REFUSED_STD_TYPES[name.value]
                    self.fail(code, message, name)
                if self.at("<"):
                    self.fail("TEMPLATE_UNSUPPORTED", f"std::{name.value}<...> n'est pas pris en charge.", name)
                return N("ident", token, name=f"std::{name.value}", qualified=True)
            nxt = self.peek()
            if token.value == "vector" and nxt.kind == "op" and nxt.value == "<":
                self.unqualified.append(("vector", token))
                self.advance()
                return self.construct_args(token, self.vector_type())
            if nxt.kind == "op" and nxt.value == "::":
                self.fail("SCOPE_UNSUPPORTED", f"Nom qualifié '{token.value}::...' non pris en charge.", token)
            if nxt.kind == "op" and nxt.value == "{":
                self.advance()
                return self.construct_args(token, CType("struct", tag=token.value))
        return super().primary()
