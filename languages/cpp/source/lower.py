"""Check and type the C++ tree, then write it as IR: the C lowering, with the rules of C++.

What changes from C (languages/c/lower.py):
- a character constant has type char; bool, true and false need no header; f() has no parameter;
- a const global with a constant value is a constant expression (array sizes, case labels) and is
  private to its file, as in C++;
- references: reading `x`, a parameter `int& x`, is unary "*" on it; an argument for it is lent
  with unary "&mut"; `const T&` of a scalar is a copy, of a vector or a structure a borrow "&";
- std::vector<T> is `type:vec`; a value is an `array` with operator "vec" (its elements) or
  "vec_fill" (value, count); a method is a call `vec.<name>` whose first operand is a `member`
  naming the method on the vector; `at(i)` is an index;
- a structure is an IR class: fields, methods whose first parameter is `self` (`type:ref` for a
  const method, `type:ref_mut` otherwise) and a constructor `new`; a value is an `array` with
  operator "struct" (its fields, named in `callee`); a method call is `method.<name>`;
- a copy of a value that is not Copy in Rust (a vector, a structure holding one) is unary "clone";
- std::cout << ... is `io.print` (std::cerr: `io.eprint`) with pieces; a floating-point value has
  conversion "g": printed as the stream does (%g, 6 significant digits). A piece that may fail or
  has an effect starts a new print, because the stream writes each piece before it evaluates the
  next one;
- a range-based for is a `foreach` loop over unary "iter_copied", "iter_cloned", "iter" or
  "iter_mut" around the container.
What Rust's borrows would refuse (a variable lent twice in one call, a container changed in its own
range-based for) stops the translation with a diagnostic.
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field, replace

from engine.diagnostics.models import DiagnosticSeverity, SourceLocation
from engine.ir.schema import (
    IRClass,
    IRConstant,
    IRExpression,
    IRFunction,
    IRLoop,
    IRMethod,
    IRParameter,
    IRReturn,
    IRStatement,
    IRType,
    IRVariable,
)
from languages.c.lexer import Directive, Token, tokenize
from languages.c.lower import (
    _MATH1,
    _MATH2,
    Header,
    Lowerer,
    Refused,
    Shared,
    Signature,
    Var,
    _binary,
    _bool,
    _call,
    _cast,
    _constant,
    _doc_comment,
    _float,
    _format,
    _has_call,
    _id,
    _ident,
    _int,
    _line_node,
    _member,
    _string,
)
from languages.c.parser import N, Parser
from languages.c.types import BITS, BOOL, F32, F64, I32, I64, I8, U8, USIZE, VOID, CType, fits, from_ir, ir_type, promote, scalar

from .parser import CppParser

ADAPTER_VERSION = "0.1.0"
PARSER_LABEL = "codetranslator-cpp-subset"
CPP_HEADERS = frozenset({
    "iostream", "cstdio", "cmath", "cstdlib", "climits", "cstdint", "cstddef", "vector", "algorithm", "utility",
    "bits/stdc++.h", "stdio.h", "stdlib.h", "math.h", "limits.h", "stdint.h", "stddef.h", "stdbool.h",
})
# Headers that declare what a C name needs, in C++.
_PROVIDERS = {
    "stdio.h": ("cstdio", "stdio.h"), "stdlib.h": ("cstdlib", "stdlib.h"), "math.h": ("cmath", "math.h"),
    "limits.h": ("climits", "limits.h"), "stdint.h": ("cstdint", "stdint.h"), "stddef.h": ("cstddef", "stddef.h"),
    "iostream": ("iostream",), "vector": ("vector",), "algorithm": ("algorithm",),
    # libstdc++ declares std::swap, std::min and std::max in the headers that <vector> and <iostream> include.
    "utility": ("utility", "algorithm", "vector", "iostream"), "minmax": ("algorithm", "vector", "iostream"),
    "abs": ("cstdlib", "cmath", "stdlib.h", "math.h"),
}
_STREAMS = {"cout": "io.print", "cerr": "io.eprint"}
_MANIPULATORS = {"fixed", "scientific", "setprecision", "setw", "setfill", "boolalpha", "noboolalpha", "hex", "dec", "oct",
                 "showpoint", "left", "right", "showpos", "defaultfloat", "flush", "ends", "ws"}
_STD_FUNCTIONS = {"swap", "min", "max", "sort", "reverse", "abs"}
_VECTOR_REFUSED = {
    "begin", "end", "rbegin", "rend", "cbegin", "cend", "insert", "erase", "data", "assign", "reserve", "capacity",
    "shrink_to_fit", "swap", "emplace", "max_size", "get_allocator",
}
_EMPTY = "vecteur vide"


@dataclass
class Field:
    name: str
    ctype: CType
    default: N | None
    node: N


@dataclass
class Method:
    name: str
    ret: CType
    params: list[tuple[str, CType]]
    const: bool
    node: N
    defaults: list[N | None]


@dataclass
class Struct:
    name: str
    node: N
    owner: str  # the module that defines it in Rust
    header: str | None  # the header that declares it (None: the owner itself)
    fields: list[Field] = field(default_factory=list)
    methods: dict[str, Method] = field(default_factory=dict)
    ctor: Method | None = None
    copyable: bool = True

    def field(self, name: str) -> Field | None:
        return next((f for f in self.fields if f.name == name), None)


def parse_tree(source: str, types: frozenset[str] = frozenset()) -> tuple[list[N], list[Directive], list[tuple[int, str]], set[str]]:
    tokens, directives, comments = tokenize(source, cpp=True)
    parser = CppParser(tokens, types)
    items = parser.unit()
    used = set(parser.used_types) | {f"@{name}@{token.line}" for name, token in parser.unqualified}
    return items, directives, comments, used


class CppLowerer(Lowerer):
    language = "cpp"
    char_type = I8
    extension = ".cpp"

    def __init__(self, path: str, items: list[N], directives: list[Directive], comments: list[tuple[int, str]],
                 used_types: set[str], headers: dict[str, Header], shared: Shared, project: bool) -> None:
        super().__init__(path, [i for i in items if i.kind != "using"], directives, comments, used_types, headers, shared, project)
        self.using_std = any(i.kind == "using" for i in items)
        self.structs: dict[str, Struct] = {}
        self.defaults: dict[str, list[N | None]] = {}
        self.context: tuple[Struct, Method | None] | None = None  # the structure whose method (None: constructor) is lowered
        self.fields_visible = True

    # -- dialect -----------------------------------------------------------------------------
    def known_headers(self) -> frozenset[str]:
        return CPP_HEADERS

    def adapter_version(self) -> str:
        return ADAPTER_VERSION

    def parser_label(self) -> str:
        return PARSER_LABEL

    def tokens_of(self, text: str) -> tuple[list[Token], list[Directive], list[tuple[int, str]]]:
        return tokenize(text, cpp=True)

    def parser_of(self, tokens: list[Token]) -> Parser:
        return CppParser(tokens, frozenset(self.structs))

    def require(self, header: str, what: str, at: N | None) -> None:
        if not header or header == "stdbool.h":
            return
        providers = _PROVIDERS.get(header, (header,))
        if self.system & {*providers, "bits/stdc++.h"}:
            return
        self.refuse("UNDEFINED_SYMBOL", f"'{what}' est utilisé sans #include <{providers[0]}>.", at)

    def check_used_types(self) -> None:
        for name in sorted(self.used_types):
            if name.startswith("@"):
                _, what, line = name.split("@")
                if not self.using_std:
                    self.refuse("UNDEFINED_SYMBOL", f"'{what}' sans std:: exige using namespace std;.", _line_node(int(line)))
                continue
            base = name.removeprefix("std::")
            if base == "vector":
                self.require("vector", "std::vector", None)
            elif base == "size_t":
                if not self.system:
                    self.refuse("UNDEFINED_SYMBOL", "'size_t' est utilisé sans #include <cstddef>.", None)
            elif base in ("int8_t", "uint8_t", "int16_t", "uint16_t", "int32_t", "uint32_t", "int64_t", "uint64_t"):
                self.require("stdint.h", name, None)

    def std_name(self, name: str, at: N) -> str | None:
        """`std::x`, or `x` with `using namespace std;`: the name x. None for another name."""
        if name.startswith("std::"):
            return name[5:]
        return None

    # -- structures --------------------------------------------------------------------------
    def header_included(self, header: Header) -> None:
        if header.using:
            self.using_std = True
        for node in header.structs:
            if node.name not in self.structs or self.structs[node.name].header != header.path:
                self.declare_struct(node, header.path)

    def declare_types(self) -> None:
        for item in self.items:
            if item.kind == "struct":
                self.declare_struct(item, None)
        for info in list(self.structs.values()):
            self.complete_struct(info)

    def header_owner(self, header: str, name: str, at: N) -> str:
        stem = posixpath.splitext(header)[0]
        for extension in (".cpp", ".cc", ".cxx"):
            candidate = stem + extension
            if candidate == self.path or candidate in self.shared.paths:
                return candidate
        return self.refuse("HEADER_STRUCT_UNSUPPORTED", f"La structure '{name}' de {header} n'a pas de fichier {posixpath.basename(stem)}.cpp "
                           "qui la définisse en Rust.", at, "Placez la structure dans le fichier .cpp du même nom que l'en-tête.")

    def declare_struct(self, node: N, header: str | None) -> None:
        name = node.name
        if name in self.structs:
            self.refuse("PARSE_ERROR", f"La structure '{name}' est définie deux fois.", node)
        if name in scalar_names() or name in self.functions or name in self.macros:
            self.refuse("NAME_CONFLICT", f"Le nom '{name}' est déjà utilisé.", node)
        owner = self.path if header is None else self.header_owner(header, name, node)
        self.structs[name] = Struct(name, node, owner, header)

    def complete_struct(self, info: Struct) -> None:
        """Fields and signatures of a structure (its bodies are lowered by lower_types)."""
        node = info.node
        self.where = info.header or self.path
        try:
            for decl in node.fields:
                ctype = self.resolve(self.declared_type(decl.base, decl.dims, decl.init, decl), decl)
                if ctype.const:
                    self.refuse("UNSUPPORTED_CONSTRUCT", f"Le champ const '{decl.name}' n'est pas pris en charge.", decl)
                if _contains_struct(ctype, info.name):
                    self.refuse("PARSE_ERROR", f"La structure '{info.name}' se contient elle-même.", decl)
                if info.field(decl.name) is not None:
                    self.refuse("PARSE_ERROR", f"Le champ '{decl.name}' est déclaré deux fois.", decl)
                if decl.init is not None and decl.style == "paren":
                    self.refuse("PARSE_ERROR", "Initialisation d'un champ entre parenthèses.", decl)
                info.fields.append(Field(decl.name, ctype, decl.init, decl))
            for method in node.methods:
                if method.name in info.methods or info.field(method.name) is not None:
                    self.refuse("OVERLOAD_UNSUPPORTED", f"Le nom '{method.name}' est déjà utilisé dans '{info.name}' (surcharge non prise en charge).", method)
                if method.variadic:
                    self.refuse("UNSUPPORTED_CONSTRUCT", f"La méthode variadique '{method.name}' n'est pas prise en charge.", method)
                if method.name in ("new", "clone"):
                    self.refuse("RESERVED_NAME", f"Une méthode nommée '{method.name}' entrerait en conflit avec le Rust produit.", method)
                ret = self.resolve(method.ret.plain(), method)
                info.methods[method.name] = Method(method.name, ret, self.params(method), method.const, method, [p.default for p in method.params])
            if len(node.ctors) > 1:
                self.refuse("CONSTRUCTOR_OVERLOAD_UNSUPPORTED", f"'{info.name}' a plusieurs constructeurs : un seul est pris en charge.", node.ctors[1])
            if node.ctors:
                ctor = node.ctors[0]
                info.ctor = Method("new", CType("struct", tag=info.name), self.params(ctor), False, ctor, [p.default for p in ctor.params])
            info.copyable = all(self.copyable(f.ctype) for f in info.fields)
        finally:
            self.where = self.path

    def copyable(self, ctype: CType) -> bool:
        if ctype.is_vector:
            return False
        if ctype.is_array:
            assert ctype.element is not None
            return self.copyable(ctype.element)
        if ctype.is_struct:
            assert ctype.tag is not None
            info = self.structs.get(ctype.tag)
            return info is not None and info.copyable
        return True

    def struct(self, ctype: CType, at: N | None) -> Struct:
        assert ctype.tag is not None
        info = self.structs.get(ctype.tag)
        if info is None:
            return self.refuse("UNDEFINED_TYPE", f"Le type '{ctype.tag}' n'est pas déclaré.", at)
        if info.owner != self.path:
            self.imports.setdefault(info.owner, set()).add(info.name)
        return info

    def resolve(self, ctype: CType, at: N | None) -> CType:
        """Check that every structure a type names is known (and import it from its module)."""
        if ctype.is_struct:
            self.struct(ctype, at)
        elif ctype.element is not None:
            self.resolve(ctype.element, at)
        if ctype.name == "auto":
            self.refuse("PARSE_ERROR", "auto n'est permis que pour une variable initialisée.", at)
        return ctype

    def lower_types(self) -> tuple[IRClass, ...]:
        classes = []
        for info in self.structs.values():
            if info.owner != self.path:
                continue
            self.where = info.header or self.path
            try:
                classes.append(self.lower_struct(info))
            finally:
                self.where = self.path
                self.context = None
        return tuple(classes)

    def lower_struct(self, info: Struct) -> IRClass:
        node = info.node
        fields = []
        for item in info.fields:
            default = self.field_default(item) if item.default is not None else None
            fields.append(IRVariable(_id("var"), item.name, ir_type(item.ctype), default, True, "field", self.location(item.node), True))
        methods = []
        if info.ctor is not None:
            methods.append(self.lower_ctor(info))
        for method in info.methods.values():
            methods.append(self.lower_method(info, method))
        derives = (IRType("trait:Clone", "Clone", "named"),) + ((IRType("trait:Copy", "Copy", "named"),) if info.copyable else ())
        comments = self.comments
        doc = _doc_comment(comments, node.line) if info.header is None else None
        return IRClass(_id("class"), info.name, derives, tuple(fields), tuple(methods), True, doc, self.location(node))

    def field_default(self, item: Field) -> IRExpression:
        """A default member initializer: evaluated where no other field is visible."""
        scopes, context = self.scopes, self.context
        self.scopes, self.context = [], None
        assert item.default is not None
        try:
            return self.init_value(item.ctype, item.default, item.node.style or "=", item.default)
        finally:
            self.scopes, self.context = scopes, context

    def begin(self, name: str, ret: CType, params: list[tuple[str, CType]], node: N) -> None:
        self.current = Signature(name, ret, params, False, self.path, node.line, True, True)
        self.scopes = [{}]
        for (pname, ctype), param in zip(params, node.params, strict=True):
            if pname in self.globals or pname in self.macros:
                self.refuse("NAME_SHADOWING", f"Le paramètre '{pname}' masque une variable ou une constante globale du même nom.", param)
            self.scopes[0][pname] = Var(pname, ctype, "param")

    def ir_parameters(self, key: str, params: list[tuple[str, CType]], node: N) -> list[IRParameter]:
        writes = self.shared.writes(self.path, key)
        result = []
        for number, (pname, ctype) in enumerate(params):
            mutable = ctype.is_array and number < len(writes) and writes[number]
            result.append(IRParameter(_id("param"), pname, ir_type(ctype, mutable), location=self.location(node.params[number])))
        return result

    def lower_method(self, info: Struct, method: Method) -> IRMethod:
        node = method.node
        key = f"{info.name}::{method.name}"
        self.context = (info, method)
        self.begin(key, method.ret, method.params, node)
        body = self.statements(node.body.items, node.body)
        if self.falls_through(body) and method.ret.name != "void":
            self.refuse("MISSING_RETURN", f"La méthode '{method.name}' peut se terminer sans return.", node, "Ajoutez un return à la fin de la méthode.")
        receiver = IRParameter(_id("param"), "self", ir_type(CType("struct", tag=info.name, ref="const" if method.const else "mut")))
        parameters = (receiver, *self.ir_parameters(key, method.params, node))
        self.current = None
        return IRMethod(_id("method"), method.name, "public", False, False, parameters, ir_type(method.ret), body, self.location(node))

    def lower_ctor(self, info: Struct) -> IRMethod:
        assert info.ctor is not None
        ctor = info.ctor
        node = ctor.node
        key = f"{info.name}::new"
        self.context = (info, None)
        self.begin(key, VOID, ctor.params, node)
        given: dict[str, N] = {}
        for init in node.inits:
            if info.field(init.name) is None:
                self.refuse("PARSE_ERROR", f"'{init.name}' n'est pas un champ de '{info.name}'.", init)
            if init.name in given:
                self.refuse("PARSE_ERROR", f"Le champ '{init.name}' est initialisé deux fois.", init)
            given[init.name] = init
        values = []
        self.fields_visible = False  # an initializer that reads a field would depend on the order of the fields
        try:
            for item in info.fields:
                init = given.get(item.name)
                if init is not None:
                    values.append(self.member_init(item, init))
                elif item.default is not None:
                    values.append(self.field_default(item))
                else:
                    values.append(self.value_init(item.ctype, item.node))
                    if item.ctype.is_arithmetic or item.ctype.is_array:
                        self.report("UNINITIALIZED_FIELD", f"Le champ '{item.name}' n'est pas initialisé par le constructeur en C++ : il vaut zéro en Rust.",
                                    item.node, DiagnosticSeverity.INFO)
        finally:
            self.fields_visible = True
        literal = self.struct_literal(info, values, node)
        this = IRVariable(_id("var"), "this", ir_type(CType("struct", tag=info.name)), literal, True, "local", self.location(node))
        body = self.statements(node.body.items, node.body)
        parameters = tuple(self.ir_parameters(key, ctor.params, node))
        self.current = None
        start = IRStatement(_id("stmt"), "declaration", variable_decl=this, location=self.location(node))
        return IRMethod(_id("method"), "new", "public", True, False, parameters, ir_type(CType("struct", tag=info.name)), (start, *body),
                        self.location(node))

    def member_init(self, item: Field, init: N) -> IRExpression:
        if item.ctype.is_vector:
            return self.vector_value(item.ctype, init.args, "brace" if init.brace else "paren", init)
        if item.ctype.is_struct:
            return self.struct_value(self.struct(item.ctype, init), init.args, "brace" if init.brace else "paren", init)
        if len(init.args) != 1:
            if not init.args:
                return self.value_init(item.ctype, init)
            self.refuse("PARSE_ERROR", f"Le champ '{item.name}' reçoit {len(init.args)} valeurs.", init)
        return self.element(item.ctype, init.args[0], init.brace)

    def struct_literal(self, info: Struct, values: list[IRExpression], at: N) -> IRExpression:
        return IRExpression(_id("expr"), "array", operator="struct", callee=",".join(f.name for f in info.fields),
                            raw=info.name, value_type=ir_type(CType("struct", tag=info.name)), operands=tuple(values), location=self.location(at))

    # -- functions ---------------------------------------------------------------------------
    def declare(self, item: N, origin: str | None) -> None:
        name = item.name
        if name in self.structs:
            self.refuse("NAME_CONFLICT", f"Le nom '{name}' est déjà celui d'une structure.", item)
        params = self.params(item)
        known = self.functions.get(name)
        if known is not None and [t for _, t in known.params] != [t for _, t in params]:
            self.refuse("OVERLOAD_UNSUPPORTED", f"Plusieurs fonctions s'appellent '{name}' (surcharge) : non pris en charge.", item,
                        "Donnez un nom différent à chaque fonction.")
        defaults = [p.default for p in item.params]
        merged = self.defaults.get(name)
        if merged is None:
            merged = defaults
        else:
            for number, default in enumerate(defaults):
                if default is not None and merged[number] is not None:
                    self.refuse("PARSE_ERROR", f"La valeur par défaut d'un paramètre de '{name}' est donnée deux fois.", item)
                merged[number] = merged[number] or default
        seen = False
        for default in merged:
            if default is not None:
                seen = True
            elif seen:
                self.refuse("PARSE_ERROR", f"Les paramètres de '{name}' qui suivent une valeur par défaut doivent en avoir une.", item)
        self.defaults[name] = merged
        super().declare(item, origin)

    def params(self, item: N) -> list[tuple[str, CType]]:
        result: list[tuple[str, CType]] = []
        for param in item.params:
            base = param.base
            if base.name == "auto":
                self.refuse("PARSE_ERROR", "Un paramètre ne peut pas être déclaré auto.", param)
            if param.ref:
                if param.dims:
                    self.refuse("REFERENCE_UNSUPPORTED", "Les références vers des tableaux ne sont pas prises en charge.", param)
                referent = self.resolve(base.referent(), param)
                if referent.is_arithmetic:
                    ctype = referent if param.ref == "const" else CType(referent.name, ref="mut")
                else:
                    ctype = CType(referent.name, referent.element, tag=referent.tag, ref=param.ref)
            else:
                ctype = self.resolve(self.declared_type(base, param.dims, None, param, parameter=True), param)
            if ctype.name == "void":
                self.refuse("PARSE_ERROR", f"Paramètre '{param.name}' de type void.", param)
            if any(name == param.name for name, _ in result):
                self.refuse("PARSE_ERROR", f"Paramètre '{param.name}' déclaré deux fois.", param)
            result.append((param.name, ctype))
        return result

    def function(self, item: N) -> IRFunction:
        if item.ret.is_struct or item.ret.is_vector:
            self.resolve(item.ret, item)
        return super().function(item)

    # -- globals -----------------------------------------------------------------------------
    def declare_global(self, decl: N) -> None:
        if decl.ref:
            self.refuse("REFERENCE_UNSUPPORTED", f"La référence globale '{decl.name}' n'est pas prise en charge.", decl)
        if decl.base.name == "auto":
            self.refuse("UNSUPPORTED_CONSTRUCT", f"Variable globale '{decl.name}' déclarée auto : écrivez son type.", decl)
        if decl.name in self.structs:
            self.refuse("NAME_CONFLICT", f"Le nom '{decl.name}' est déjà celui d'une structure.", decl)
        super().declare_global(decl)
        var = self.globals[decl.name]
        var.ctype = self.resolve(var.ctype, decl)
        if _contains_vector(var.ctype):
            self.refuse("GLOBAL_VECTOR_UNSUPPORTED", f"Le vecteur global '{decl.name}' n'est pas pris en charge (Rust n'a pas de vecteur statique) : "
                        "déclarez-le dans une fonction et passez-le en paramètre.", decl)
        if var.ctype.const and var.ctype.is_arithmetic and decl.init is not None:
            self.scopes = []
            value = self.init_value(var.ctype, decl.init, decl.style or "=", decl)
            known = self.constant(value)
            if known is not None:
                self.values[decl.name] = known  # a constant expression of C++

    def is_constant(self, value: IRExpression) -> bool:
        if value.kind == "identifier" and value.raw in self.globals:
            var = self.globals[value.raw]
            return var.ctype.const and value.raw in self.values
        return super().is_constant(value)

    def global_value(self, decl: N) -> IRConstant | IRVariable:
        var = self.globals[decl.name]
        ctype = var.ctype
        self.scopes = []
        initializer = self.init_value(ctype, decl.init, decl.style or "=", decl) if decl.init is not None else self.value_init(ctype, decl)
        if not self.is_constant(initializer):
            self.refuse("PARSE_ERROR", f"La valeur initiale de la variable globale '{decl.name}' doit être une constante.", decl.init or decl)
        exported = not decl.flags["static"] and not ctype.const  # a const global is private to its file in C++
        if ctype.const:
            return IRConstant(_id("const"), decl.name, initializer, ir_type(ctype.plain()), exported, self.location(decl))
        if ctype.is_array or ctype.is_struct:
            if var.written:
                code = "GLOBAL_ARRAY_MUTATED" if ctype.is_array else "GLOBAL_STRUCT_MUTATED"
                self.refuse(code, f"La variable globale '{decl.name}' est modifiée : non pris en charge pour un tableau ou une structure "
                            "(passez-la en paramètre depuis une variable locale).", decl)
            return IRVariable(_id("var"), decl.name, ir_type(ctype.plain()), initializer, False, "module", self.location(decl), exported)
        return IRVariable(_id("var"), decl.name, ir_type(ctype), initializer, var.written, "module", self.location(decl), exported)

    # -- constants ---------------------------------------------------------------------------
    def constant(self, value: IRExpression) -> int | float | bool | None:
        known = dict(self.values)
        for scope in self.scopes:
            for name, var in scope.items():
                if var.known is not None:
                    known[name] = var.known
                else:
                    known.pop(name, None)
        return _constant(value, known)

    # -- statements --------------------------------------------------------------------------
    def statement(self, node: N) -> list[IRStatement]:
        if node.kind == "range_for":
            return [self.range_for(node)]
        return super().statement(node)

    def return_statement(self, node: N) -> IRStatement:
        assert self.current is not None
        if node.value is not None and node.value.kind == "ident" and self.current.ret.name != "void" and not self.current.ret.is_arithmetic:
            var = self.lookup(node.value.name)
            if var is not None and var.kind in ("local", "param") and not var.ctype.ref and var.ctype.plain() == self.current.ret:
                # return of a local variable or a parameter received by value: moved, as in C++
                loc = self.location(node)
                value = _ident(node.value.name, var.ctype, node.value, self)
                return IRStatement(_id("stmt"), "return", return_stmt=IRReturn(_id("ret"), value, loc), location=loc)
        return super().return_statement(node)

    def declaration(self, decl: N) -> IRStatement:
        loc = self.location(decl)
        name = decl.name
        if name in self.globals or name in self.macros or name in self.functions or name in self.structs:
            self.refuse("NAME_SHADOWING", f"La variable locale '{name}' masque un nom global du module.", decl, "Renommez la variable locale.")
        if name in self.scopes[-1]:
            self.refuse("PARSE_ERROR", f"'{name}' est déclaré deux fois dans le même bloc.", decl)
        if self.context is not None and self.context[0].field(name) is not None:
            self.refuse("NAME_SHADOWING", f"La variable locale '{name}' masque un champ de '{self.context[0].name}'.", decl, "Renommez la variable locale.")
        if decl.ref:
            self.refuse("REFERENCE_UNSUPPORTED", f"La référence locale '{name}' n'est pas prise en charge (seuls les paramètres et les boucles "
                        "for sur un conteneur peuvent être des références).", decl)
        initializer: IRExpression | None
        if decl.base.name == "auto":
            ctype, initializer = self.deduced(decl)
        else:
            ctype = self.resolve(self.declared_type(decl.base, decl.dims, decl.init if decl.init is not None and decl.init.kind == "init_list" else None, decl), decl)
            if ctype.name == "void":
                self.refuse("PARSE_ERROR", f"Variable '{name}' de type void.", decl)
            if decl.init is None:
                initializer = self.default_value(ctype, decl, name)
            else:
                initializer = self.init_value(ctype, decl.init, decl.style or "=", decl)
        var = Var(name, ctype, "local")
        if ctype.const and ctype.is_arithmetic and initializer is not None:
            known = self.constant(initializer)
            if known is not None:
                var.known = known
        self.scopes[-1][name] = var
        variable = IRVariable(_id("var"), name, ir_type(ctype.plain()), initializer, not ctype.const, "local", loc)
        return IRStatement(_id("stmt"), "declaration", variable_decl=variable, location=loc)

    def deduced(self, decl: N) -> tuple[CType, IRExpression]:
        """`auto x = e;`: the type of e, without reference and without const (const auto keeps const)."""
        init = decl.init
        if init is None:
            self.refuse("PARSE_ERROR", f"La variable auto '{decl.name}' n'a pas de valeur initiale.", decl)
        if decl.dims:
            self.refuse("PARSE_ERROR", "Un tableau ne peut pas être déclaré auto.", decl)
        if decl.style == "paren":
            if len(init.args) != 1:
                self.refuse("PARSE_ERROR", f"auto {decl.name}(...) attend une seule valeur.", decl)
            node = init.args[0]
        elif init.kind == "init_list":
            if decl.style == "=" or len(init.items) != 1:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"auto {decl.name} = {{...}} déduit std::initializer_list : non pris en charge.", decl)
            node = init.items[0]
        else:
            node = init
        if node.kind == "init_list":
            self.refuse("PARSE_ERROR", "Une liste { ... } ne donne pas de type à auto.", node)
        value, vtype = self.value(node)
        if vtype.name == "void":
            self.refuse("PARSE_ERROR", "Une fonction void n'a pas de valeur.", node)
        if vtype.is_array:
            self.refuse("POINTER_UNSUPPORTED", "auto sur un tableau déduit un pointeur : non pris en charge.", node)
        ctype = self.resolve(vtype.referent(), node)
        if decl.base.const:
            ctype = CType(ctype.name, ctype.element, ctype.size, ctype.size_text, True, tag=ctype.tag)
        return ctype, self.copy(value, ctype)

    def range_for(self, node: N) -> IRStatement:
        loc = self.location(node)
        container, ctype = self.value(node.iterable)
        if not (ctype.is_vector or ctype.is_array and ctype.size is not None):
            what = "un tableau reçu en paramètre (un pointeur en C++)" if ctype.is_array else ctype.describe()
            self.refuse("RANGE_FOR_UNSUPPORTED", f"Boucle for sur {what} : seuls les vecteurs et les tableaux de taille connue sont pris en charge.", node.iterable)
        element = ctype.element
        assert element is not None
        if node.dims:
            self.refuse("PARSE_ERROR", "Déclarateur de tableau dans une boucle for sur un conteneur.", node)
        if node.base.name == "auto":
            btype = element
        else:
            btype = self.resolve(node.base.referent(), node)
            if btype.plain() != element.plain():
                self.refuse("RANGE_FOR_CONVERSION", f"La variable '{node.name}' est de type {btype.describe()}, les éléments de type {element.describe()} : "
                            "conversion non prise en charge.", node, "Déclarez-la avec auto ou avec le type des éléments.")
        constant = node.base.const
        if node.ref == "mut":
            if ctype.const or not self.writable(node.iterable):
                self.refuse("PARSE_ERROR", "Référence modifiable sur un conteneur const.", node)
            binding = CType(element.name, element.element, element.size, element.size_text, tag=element.tag, ref="mut")
            mode = "iter_mut"
            self.mark_written(node.iterable)
        elif node.ref == "const" and not element.is_arithmetic:
            binding, mode = CType(element.name, element.element, element.size, element.size_text, tag=element.tag, ref="const"), "iter"
        else:
            binding = CType(element.name, element.element, element.size, element.size_text, constant, tag=element.tag)
            mode = "iter_copied" if self.copyable(element) else "iter_cloned"
        if node.name in self.globals or node.name in self.macros or node.name in self.functions:
            self.refuse("NAME_SHADOWING", f"La variable '{node.name}' masque un nom global du module.", node)
        self.scopes.append({node.name: Var(node.name, binding, "local")})
        self.loops += 1
        try:
            body = self.scoped(node.body)
        finally:
            self.loops -= 1
            self.scopes.pop()
        root = _root_name(container)
        if root is not None and _writes(body, root):
            self.refuse("RANGE_FOR_MODIFIES_CONTAINER", f"La boucle modifie '{root}', le conteneur qu'elle parcourt : refusé par Rust "
                        "(et indéfini en C++ si sa taille change).", node, "Parcourez-le par indice (for (size_t i = 0; ...)).")
        iterable = IRExpression(_id("expr"), "unary", operator=mode, value_type=ir_type(ctype.plain()), operands=(container,), location=loc)
        variable = IRVariable(_id("var"), node.name, ir_type(binding.plain()), None, not constant, "local", self.location(node.at_name))
        init = IRStatement(_id("stmt"), "declaration", variable_decl=variable, location=loc)
        loop = IRLoop(_id("loop"), "foreach", iterable=iterable, binding_name=node.name, init_stmt=init, body=body, location=loc)
        return IRStatement(_id("stmt"), "loop", loop_stmt=loop, location=loc)

    # -- initialization --------------------------------------------------------------------
    def init_value(self, ctype: CType, init: N, style: str, at: N) -> IRExpression:
        """Value of a `ctype` written `= init`, `{...}` (style brace) or `(...)` (style paren)."""
        if ctype.is_array:
            if style == "paren":
                self.refuse("PARSE_ERROR", "Un tableau ne s'initialise pas entre parenthèses.", at)
            return self.initial(ctype, init, at)
        if ctype.is_vector:
            if style == "paren":
                return self.vector_value(ctype, init.args, "paren", at)
            if init.kind == "init_list":
                return self.vector_value(ctype, init.items, "brace", at)
            return self.copy_from(init, ctype)
        if ctype.is_struct:
            info = self.struct(ctype, at)
            if style == "paren":
                return self.struct_value(info, init.args, "paren", at)
            if init.kind == "init_list":
                return self.struct_value(info, init.items, "brace", at)
            return self.copy_from(init, ctype)
        if style == "paren":
            if len(init.args) != 1:
                self.refuse("PARSE_ERROR", "Une variable simple s'initialise avec une seule valeur.", at)
            return self.converted(init.args[0], ctype.plain(), "valeur initiale")
        if init.kind == "init_list":
            if not init.items:
                return self.value_init(ctype, at)
            if len(init.items) != 1 or init.items[0].kind == "init_list":
                self.refuse("PARSE_ERROR", "Une variable simple s'initialise avec une seule valeur.", init)
            return self.element(ctype.plain(), init.items[0], True)
        return self.converted(init, ctype.plain(), "valeur initiale")

    def initial(self, ctype: CType, init: N, at: N) -> IRExpression:
        if ctype.is_array:
            assert ctype.element is not None and ctype.size is not None
            if init.kind == "init_list" and not (ctype.element.is_arithmetic or ctype.element.is_array):
                if len(init.items) > ctype.size:
                    self.refuse("PARSE_ERROR", f"Trop de valeurs pour un tableau de {ctype.size} éléments.", init)
                items = [self.element(ctype.element, item, True) for item in init.items]
                items += [self.value_init(ctype.element, at) for _ in range(ctype.size - len(items))]
                return IRExpression(_id("expr"), "array", value_type=ir_type(ctype.plain()), operands=tuple(items), location=self.location(init))
            return super().initial(ctype, init, at)
        return self.init_value(ctype, init, "=", at)

    def zero(self, ctype: CType, at: N) -> IRExpression:
        if ctype.is_vector or ctype.is_struct:
            return self.value_init(ctype, at)
        return super().zero(ctype, at)

    def default_value(self, ctype: CType, at: N, name: str) -> IRExpression | None:
        """A variable declared without a value."""
        if ctype.is_vector:
            return self.vector_value(ctype, [], "brace", at)
        if ctype.is_struct:
            info = self.struct(ctype, at)
            if info.ctor is None and any(f.default is None and _has_scalar(f.ctype) for f in info.fields):
                self.report("UNINITIALIZED_STRUCT", f"Des champs de '{name}' ne sont pas initialisés en C++ : ils valent zéro en Rust.", at, DiagnosticSeverity.INFO)
            return self.value_init(ctype, at)
        if ctype.is_array:
            self.report("UNINITIALIZED_ARRAY", f"Le tableau '{name}' n'est pas initialisé en C++ : ses éléments valent zéro en Rust.", at, DiagnosticSeverity.INFO)
            return super().zero(ctype, at)
        if ctype.const:
            self.refuse("PARSE_ERROR", f"La constante '{name}' n'a pas de valeur.", at)
        return None

    def value_init(self, ctype: CType, at: N) -> IRExpression:
        """`T{}`: zero, an empty vector, or a structure built without argument."""
        if ctype.is_vector:
            return IRExpression(_id("expr"), "array", operator="vec", value_type=ir_type(ctype.plain()), location=self.location(at))
        if ctype.is_struct:
            return self.struct_value(self.struct(ctype, at), [], "brace", at)
        if ctype.is_array:
            assert ctype.element is not None and ctype.size is not None
            if ctype.element.is_arithmetic or ctype.element.is_array:
                return super().zero(ctype, at)
            items = tuple(self.value_init(ctype.element, at) for _ in range(ctype.size))
            return IRExpression(_id("expr"), "array", value_type=ir_type(ctype.plain()), operands=items, location=self.location(at))
        return super().zero(ctype, at)

    def vector_value(self, ctype: CType, args: list[N], style: str, at: N) -> IRExpression:
        element = ctype.element
        assert element is not None
        loc = self.location(at)
        kind = ir_type(ctype.plain())
        if style == "brace":
            items = tuple(self.element(element, a, True) for a in args)
            return IRExpression(_id("expr"), "array", operator="vec", value_type=kind, operands=items, location=loc)
        if not args:
            return IRExpression(_id("expr"), "array", operator="vec", value_type=kind, location=loc)
        if len(args) == 1 and args[0].kind != "init_list":
            value, vtype = self.value(args[0])
            if vtype.referent().is_vector:
                return self.copy_from(args[0], ctype.plain())
            count = self.converted(args[0], USIZE, "taille du vecteur")
            fill = self.value_init(element, at)
        elif len(args) == 2:
            count = self.converted(args[0], USIZE, "taille du vecteur")
            fill = self.element(element, args[1], False)
        else:
            return self.refuse("UNSUPPORTED_CONSTRUCT", "Ce constructeur de std::vector n'est pas pris en charge (pris en charge : (), (n), (n, valeur), { ... }).", at)
        return IRExpression(_id("expr"), "array", operator="vec_fill", value_type=kind, operands=(fill, count), location=loc)

    def struct_value(self, info: Struct, args: list[N], style: str, at: N) -> IRExpression:
        if info.ctor is not None:
            return self.ctor_call(info, args, style == "brace", at)
        if style == "paren" and args:
            self.refuse("PARSE_ERROR", f"'{info.name}' n'a pas de constructeur : initialisez-la avec {{ ... }} (C++17).", at)
        if len(args) > len(info.fields):
            self.refuse("PARSE_ERROR", f"Trop de valeurs pour '{info.name}' ({len(info.fields)} champs).", at)
        values = []
        for number, item in enumerate(info.fields):
            if number < len(args):
                values.append(self.element(item.ctype, args[number], True))
            elif item.default is not None:
                values.append(self.field_default(item))
            else:
                values.append(self.value_init(item.ctype, at))
        return self.struct_literal(info, values, at)

    def ctor_call(self, info: Struct, args: list[N], brace: bool, at: N) -> IRExpression:
        assert info.ctor is not None
        key = f"{info.name}::new"
        values = self.arguments(key, info.owner, info.ctor.params, info.ctor.defaults, args, at, brace=brace)
        if (info.owner, key) in self.shared.impure:
            self.effect_seen()
        loc = self.location(at)
        callee = IRExpression(_id("expr"), "identifier", raw=key, location=loc)
        return IRExpression(_id("expr"), "call", callee=key, value_type=ir_type(CType("struct", tag=info.name)), operands=(callee, *values), location=loc)

    def element(self, ctype: CType, node: N, brace: bool) -> IRExpression:
        """A value given for a `ctype`: an element, a field, an argument. `brace`: narrowing is refused."""
        if node.kind == "init_list":
            return self.init_value(ctype, node, "brace", node)
        if not ctype.is_arithmetic:
            return self.copy_from(node, ctype)
        value, source = self.value(node)
        self.check_scalar(source, ctype, node)
        if brace:
            self.narrowing(value, source, ctype.plain(), node)
        return self.convert(value, ctype, node)

    def check_scalar(self, source: CType, target: CType, node: N) -> None:
        if source.name == "void":
            self.refuse("PARSE_ERROR", "Une fonction void n'a pas de valeur.", node)
        if not source.is_arithmetic:
            self.refuse("PARSE_ERROR", f"Une valeur de type {source.describe()} ne se convertit pas en {target.describe()}.", node)

    def narrowing(self, value: IRExpression, source: CType, target: CType, at: N) -> None:
        """List-initialization refuses a conversion that may lose information (C++ [dcl.init.list])."""
        source = source.plain()
        if source.name == target.name:
            return
        constant = self.constant(value)
        lost = False
        if target.is_integer or target.name == "bool":
            if source.is_float:
                lost = True
            elif isinstance(constant, (int, bool)) and not isinstance(constant, float):
                lost = not fits(int(constant), target)
            else:
                lost = not _contains(target, source)
        elif target.is_float:
            if source.is_integer or source.name == "bool":
                limit = 2 ** (24 if target.name == "f32" else 53)
                lost = not (isinstance(constant, int) and abs(int(constant)) <= limit)
            elif source.name == "f64" and target.name == "f32":
                lost = constant is None
        if lost:
            self.refuse("NARROWING_CONVERSION", f"Conversion de {source.describe()} vers {target.describe()} entre accolades : refusée par le C++ "
                        "(elle peut perdre de l'information).", at, "Écrivez une conversion explicite (static_cast) ou initialisez avec =.")

    def copy_from(self, node: N, ctype: CType) -> IRExpression:
        """A vector or a structure given where a value of `ctype` is expected: the same type, copied."""
        if node.kind == "init_list":
            return self.init_value(ctype, node, "brace", node)
        value, vtype = self.value(node)
        if vtype.referent().plain() != ctype.referent().plain():
            self.refuse("PARSE_ERROR", f"Une valeur de type {vtype.referent().describe()} est donnée là où {ctype.referent().describe()} est attendu.", node)
        return self.copy(value, ctype)

    def copy(self, value: IRExpression, ctype: CType) -> IRExpression:
        """A copy of a value read from a variable, an element or a field (a temporary is moved)."""
        if self.copyable(ctype.referent()) or not _is_place(value):
            return value
        return IRExpression(_id("expr"), "unary", operator="clone", value_type=ir_type(ctype.referent().plain()), operands=(value,), location=value.location)

    def converted(self, node: N, ctype: CType, what: str) -> IRExpression:
        if node.kind == "init_list":
            return self.init_value(ctype, node, "brace", node)
        if not ctype.referent().is_arithmetic:
            return self.copy_from(node, ctype)
        value, source = self.value(node)
        if source.is_array:
            self.refuse("PARSE_ERROR", f"Tableau inattendu ({what}).", node)
        if source.name == "void":
            self.refuse("PARSE_ERROR", f"Une fonction void n'a pas de valeur ({what}).", node)
        self.check_scalar(source, ctype, node)
        return self.convert(value, ctype, node)

    # -- effects ---------------------------------------------------------------------------
    def effect(self, node: N) -> list[IRStatement]:
        if node.kind == "binary" and node.op == "<<" and self.stream_of(node) is not None:
            return self.stream(node)
        if node.kind == "paren":
            return self.effect(node.operand)
        return super().effect(node)

    def stream_of(self, node: N) -> str | None:
        root = node
        while root.kind == "binary" and root.op == "<<":
            root = root.left
        if root.kind != "ident":
            return None
        name = self.std_name(root.name, root)
        if name is None and root.name in _STREAMS and self.lookup(root.name) is None:
            if not self.using_std:
                self.refuse("UNDEFINED_SYMBOL", f"'{root.name}' sans std:: exige using namespace std;.", root)
            name = root.name
        if name in ("cin", "clog"):
            self.refuse("INPUT_UNSUPPORTED" if name == "cin" else "UNSUPPORTED_LIBRARY", f"std::{name} n'est pas pris en charge.", root)
        return _STREAMS.get(name or "")

    def stream(self, node: N) -> list[IRStatement]:
        """`std::cout << a << b;`: pieces printed in order; a piece with an effect starts a new print."""
        callee = self.stream_of(node)
        assert callee is not None
        self.require("iostream", "std::cout", node)
        operands: list[N] = []
        current = node
        while current.kind == "binary" and current.op == "<<":
            operands.append(current.right)
            current = current.left
        operands.reverse()
        groups: list[list[IRExpression]] = [[]]
        for operand in operands:
            piece = self.stream_piece(operand)
            if piece is None:
                continue
            if piece.kind != "literal" and self.has_effect(piece.operands[1]) and groups[-1]:
                groups.append([])  # C++17 prints what comes before, then evaluates this piece
            groups[-1].append(piece)
        self.effect_seen()
        statements = []
        for pieces in groups:
            if not pieces:
                continue
            merged: list[IRExpression] = []
            for piece in pieces:
                if piece.kind == "literal" and merged and merged[-1].kind == "literal":
                    merged[-1] = _string(merged[-1].raw + piece.raw)
                else:
                    merged.append(piece)
            loc = self.location(node)
            namespace, function = callee.split(".", 1)
            call = _call(_member(namespace, function, None, loc), merged, VOID, loc)
            statements.append(IRStatement(_id("stmt"), "expression", expression=call, location=loc))
        return statements

    def stream_piece(self, node: N) -> IRExpression | None:
        loc = self.location(node)
        if node.kind == "paren" and node.operand.kind == "binary" and node.operand.op == "<<" and self.stream_of(node.operand):
            self.refuse("UNSUPPORTED_CONSTRUCT", "Flux entre parenthèses non pris en charge.", node)
        if node.kind == "ident":
            name = self.std_name(node.name, node)
            if name is None and self.lookup(node.name) is None and (node.name in _MANIPULATORS or node.name == "endl"):
                name = node.name if self.using_std else None
            if name == "endl":
                return _string("\n")
            if name == "flush":
                return None
            if name in _MANIPULATORS:
                self.refuse("STREAM_FORMAT_UNSUPPORTED", f"std::{name} (mise en forme du flux) n'est pas pris en charge.", node,
                            "Utilisez printf pour une mise en forme (%.2f, %5d...).")
        if node.kind == "call" and node.callee.kind == "ident":
            name = self.std_name(node.callee.name, node.callee) or node.callee.name
            if name in _MANIPULATORS and node.callee.name not in self.functions:
                self.refuse("STREAM_FORMAT_UNSUPPORTED", f"std::{name} (mise en forme du flux) n'est pas pris en charge.", node,
                            "Utilisez printf pour une mise en forme (%.2f, %5d...).")
        if node.kind == "string":
            from languages.c.lexer import unescape

            try:
                text = "".join(unescape(part) for part in node.parts)
            except ValueError as exc:
                return self.refuse("PARSE_ERROR", f"Chaîne invalide : {exc}.", node)
            if "\0" in text:
                self.refuse("STRING_UNSUPPORTED", "Caractère nul dans une chaîne : non pris en charge.", node)
            return _string(text)
        value, ctype = self.value(node)
        if ctype.name == "void":
            self.refuse("PARSE_ERROR", "Une fonction void n'a pas de valeur à afficher.", node)
        if not ctype.is_arithmetic:
            self.refuse("PARSE_ERROR", f"Une valeur de type {ctype.describe()} ne s'affiche pas avec << (pas d'operator<<).", node)
        if ctype.name in ("i8", "u8"):
            constant = self.constant(value)
            if isinstance(constant, int) and 0 <= constant < 128 and not isinstance(constant, bool):
                return _string(chr(constant))
            return _format(self.convert(value, U8, node), "", "c", loc)
        if ctype.name == "bool":
            return _format(self.convert(value, I32, node), "", "d", loc)
        if ctype.is_float:
            return _format(self.convert(value, F64, node), "", "g", loc)
        return _format(value, "", "d", loc)

    def assignment(self, target_node: N, op: str, value_node: N, at: N) -> IRStatement:
        probe = self.static_type(target_node)
        if probe is not None and not probe.is_arithmetic:
            if op != "=":
                self.refuse("PARSE_ERROR", f"'{op}' n'est pas défini pour {probe.describe()}.", at)
            target, ttype = self.lvalue(target_node)
            value = self.converted(value_node, ttype, "valeur affectée")
            return IRStatement(_id("stmt"), "assignment", target=target, operator="=", expression=value, location=self.location(at))
        return super().assignment(target_node, op, value_node, at)

    def static_type(self, node: N) -> CType | None:
        """The type of a place, read without lowering it (None when it is not a plain variable or field)."""
        if node.kind == "paren":
            return self.static_type(node.operand)
        if node.kind == "ident":
            var = self.lookup(node.name)
            if var is not None:
                return var.ctype.referent()
            found = self.field_named(node.name)
            return found.ctype if found else None
        if node.kind in ("member", "index"):
            base = self.static_type(node.base)
            if base is None and node.base.kind == "this" and self.context is not None:
                base = CType("struct", tag=self.context[0].name)
            if base is None:
                return None
            if node.kind == "index":
                return base.element if base.element is not None else None
            if base.is_struct and base.tag in self.structs:
                found = self.structs[base.tag].field(node.name)
                return found.ctype if found else None
        return None

    def lvalue(self, node: N) -> tuple[IRExpression, CType]:
        kind = node.kind
        if kind == "paren":
            return self.lvalue(node.operand)
        if kind == "ident":
            var = self.lookup(node.name)
            if var is None:
                if self.field_named(node.name) is not None:
                    return self.member(N("member", node, base=N("this", node), name=node.name), True)
                return super().lvalue(node)
            if var.ctype.is_array:
                self.refuse("PARSE_ERROR", f"Un tableau ne s'affecte pas en entier ('{node.name}').", node)
            self.mark_written(node)
            expr = _ident(node.name, var.ctype, node, self)
            if var.ctype.ref:
                return _deref(expr, var.ctype.referent()), var.ctype.referent()
            return expr, var.ctype.plain()
        if kind == "member":
            return self.member(node, True)
        if kind == "index" or kind == "call" and self.is_at(node):
            expr, ctype = self.index(node, True)
            if ctype.is_array:
                self.refuse("PARSE_ERROR", "Un tableau ne s'affecte pas en entier.", node)
            return expr, ctype
        if kind == "call" and node.callee.kind == "member" and node.callee.name in ("back", "front"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"Modifier {node.callee.name}() n'est pas pris en charge : écrivez v[indice].", node)
        return self.refuse("PARSE_ERROR", "Cette expression ne peut pas recevoir une valeur.", node)

    def writable(self, node: N) -> bool:
        """A place the code may change (not const, not a const reference)."""
        root = node
        while root.kind in ("index", "paren", "member"):
            root = root.base if root.kind in ("index", "member") else root.operand
        if root.kind == "this":
            return self.context is not None and not (self.context[1] is not None and self.context[1].const)
        if root.kind != "ident":
            return True
        var = self.lookup(root.name)
        if var is None:
            if self.field_named(root.name) is not None:
                return self.context is not None and not (self.context[1] is not None and self.context[1].const)
            return False
        return not var.ctype.const and var.ctype.ref != "const"

    def mark_written(self, node: N) -> None:
        """`node` (a variable, or an element or field of one) is changed."""
        root = node
        while root.kind in ("index", "paren", "member") or root.kind == "call" and self.is_at(root):
            if root.kind == "call":
                root = root.callee.base
            else:
                root = root.base if root.kind in ("index", "member") else root.operand
        if root.kind == "this" or root.kind == "ident" and self.lookup(root.name) is None and self.field_named(root.name) is not None:
            assert self.context is not None
            method = self.context[1]
            if method is not None and method.const:
                self.refuse("PARSE_ERROR", f"La méthode const '{method.name}' modifie un champ.", node)
            self.effect_seen()
            return
        if root.kind != "ident":
            if root.kind == "call":
                return  # a temporary
            self.refuse("PARSE_ERROR", "Cette expression ne peut pas être modifiée.", node)
        var = self.lookup(root.name)
        if var is None:
            if root.name in self.macros or root.name in self.functions:
                self.refuse("PARSE_ERROR", f"'{root.name}' ne peut pas être modifié.", node)
            self.refuse("UNDEFINED_SYMBOL", f"'{root.name}' n'est pas déclaré.", node)
        assert var is not None
        if var.ctype.const or var.ctype.ref == "const":
            self.refuse("PARSE_ERROR", f"'{root.name}' est const : modification impossible.", node)
        var.written = True
        if var.kind == "global":
            self.globals[root.name].written = True
            self.effect_seen()
        if var.kind == "param":
            if var.ctype.is_array:
                self.mark_param(root.name)
            elif var.ctype.ref == "mut":
                self.effect_seen()

    # -- values ------------------------------------------------------------------------------
    def value(self, node: N, statement: bool = False, write: bool = False) -> tuple[IRExpression, CType]:
        kind = node.kind
        if kind == "member":
            return self.member(node, write)
        if kind == "this":
            return self.refuse("POINTER_UNSUPPORTED", "this est un pointeur : seul this->champ est pris en charge.", node)
        if kind == "construct":
            return self.construct(node)
        if kind == "init_list":
            return self.refuse("PARSE_ERROR", "Une liste { ... } n'a pas de type à cet endroit.", node)
        if kind == "binary" and node.op == "<<" and self.stream_of(node) is not None:
            return self.refuse("UNSUPPORTED_CONSTRUCT", "Un flux (std::cout << ...) n'est pris en charge que comme instruction.", node)
        if kind == "cast":
            target = node.ctype
            if not target.is_arithmetic and target.name != "void":
                self.refuse("UNSUPPORTED_CONSTRUCT", f"Conversion vers {target.describe()} non prise en charge.", node)
        if kind in ("sizeof_expr", "sizeof_type"):
            ctype = node.ctype if kind == "sizeof_type" else self.static_type(node.operand.operand if node.operand.kind == "paren" else node.operand)
            if ctype is not None and (_contains_vector(ctype) or _contains_struct(ctype, None)):
                self.refuse("SIZEOF_UNSUPPORTED", f"sizeof d'un {ctype.describe()} dépend de sa représentation : non pris en charge.", node)
        if kind == "binary" and node.op in ("==", "!=", "<", ">", "<=", ">="):
            a, b = self.static_type(node.left), self.static_type(node.right)
            if a is not None and a.is_vector or b is not None and b.is_vector:
                return self.vector_comparison(node)
        if kind == "string":
            return self.refuse("STRING_UNSUPPORTED", "Les chaînes ne sont prises en charge que dans std::cout << et printf.", node)
        return super().value(node, statement, write)

    def vector_comparison(self, node: N) -> tuple[IRExpression, CType]:
        left, a = self.value(node.left)
        right, b = self.value(node.right)
        if a.referent().plain() != b.referent().plain():
            self.refuse("PARSE_ERROR", f"Comparaison de {a.describe()} et {b.describe()}.", node)
        if node.op not in ("==", "!="):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"Comparaison {node.op} de deux vecteurs non prise en charge (== et != le sont).", node)
        if not _comparable(a.referent()):
            self.refuse("PARSE_ERROR", "Les éléments de ces vecteurs n'ont pas d'opérateur ==.", node)
        return _binary(node.op, left, right, BOOL, self.location(node)), BOOL

    def identifier(self, node: N) -> tuple[IRExpression, CType]:
        name = node.name
        std = self.std_name(name, node)
        if std is not None:
            if std in _STREAMS or std == "endl" or std in _MANIPULATORS:
                return self.refuse("UNSUPPORTED_CONSTRUCT", f"std::{std} n'est pris en charge que dans std::cout << ....", node)
            if std in ("size_t",):
                return self.refuse("PARSE_ERROR", f"std::{std} est un type.", node)
            return self.refuse("UNSUPPORTED_LIBRARY", f"std::{std} n'est pas pris en charge.", node)
        var = self.lookup(name)
        if var is not None:
            expr = _ident(name, var.ctype, node, self)
            if var.ctype.ref:
                return _deref(expr, var.ctype.referent()), var.ctype.referent()
            return expr, var.ctype
        if self.field_named(name) is not None:
            return self.member(N("member", node, base=N("this", node), name=name), False)
        if name in self.structs:
            return self.refuse("PARSE_ERROR", f"'{name}' est un type, pas une valeur.", node)
        if name in ("cout", "cerr", "endl") and not self.using_std:
            return self.refuse("UNDEFINED_SYMBOL", f"'{name}' n'est pas déclaré : écrivez std::{name} ou using namespace std;.", node)
        return super().identifier(node)

    def field_named(self, name: str) -> Field | None:
        if self.context is None or not self.fields_visible:
            return None
        return self.context[0].field(name)

    def member(self, node: N, write: bool) -> tuple[IRExpression, CType]:
        loc = self.location(node)
        if node.base.kind == "this":
            if self.context is None:
                self.refuse("PARSE_ERROR", "this hors d'une méthode.", node)
            assert self.context is not None
            info = self.context[0]
            if not self.fields_visible:
                self.refuse("FIELD_INIT_ORDER", "Un initialiseur de champ qui lit un autre champ n'est pas pris en charge.", node,
                            "Initialisez ce champ à partir des paramètres du constructeur.")
            base = IRExpression(_id("expr"), "identifier", raw="this", value_type=ir_type(CType("struct", tag=info.name)), location=loc)
        else:
            base, btype = self.value(node.base, write=write)
            if not btype.is_struct:
                if btype.is_vector:
                    self.refuse("PARSE_ERROR", f"'{node.name}' : une méthode de std::vector s'appelle avec des parenthèses.", node)
                self.refuse("PARSE_ERROR", f"'.{node.name}' sur une valeur de type {btype.describe()}.", node)
            info = self.struct(btype, node)
        item = info.field(node.name)
        if item is None:
            if node.name in info.methods:
                self.refuse("PARSE_ERROR", f"La méthode '{node.name}' s'appelle avec des parenthèses.", node)
            self.refuse("UNDEFINED_SYMBOL", f"'{info.name}' n'a pas de champ '{node.name}'.", node)
        assert item is not None
        if write:
            self.mark_written(node)
        expr = IRExpression(_id("expr"), "member", raw=node.name, operator="field", value_type=ir_type(item.ctype), operands=(base,), location=loc)
        return expr, item.ctype

    def construct(self, node: N) -> tuple[IRExpression, CType]:
        ctype = node.ctype
        if ctype.is_vector:
            ctype = self.resolve(ctype, node)
            return self.vector_value(ctype, node.args, "brace" if node.brace else "paren", node), ctype
        if ctype.is_struct:
            info = self.struct(ctype, node)
            return self.struct_value(info, node.args, "brace" if node.brace else "paren", node), CType("struct", tag=info.name)
        if not node.args:
            return self.value_init(ctype, node), ctype.plain()
        if len(node.args) != 1:
            self.refuse("PARSE_ERROR", f"{ctype.describe()}(...) attend une seule valeur.", node)
        if node.brace:
            return self.element(ctype.plain(), node.args[0], True), ctype.plain()
        value, source = self.value(node.args[0])
        self.check_scalar(source, ctype, node)
        return self.convert(value, ctype.plain(), node), ctype.plain()

    def index(self, node: N, write: bool) -> tuple[IRExpression, CType]:
        if node.kind == "call":  # v.at(i)
            base_node, index_node = node.callee.base, node.args[0]
        else:
            base_node, index_node = node.base, node.index
        base, ctype = self.value(base_node, write=write)
        if not (ctype.is_array or ctype.is_vector):
            self.refuse("PARSE_ERROR", f"Une valeur de type {ctype.describe()} ne s'indexe pas.", node)
        assert ctype.element is not None
        index, itype = self.value(index_node)
        if not itype.is_integer and itype.name != "bool":
            self.refuse("PARSE_ERROR", "L'indice doit être un entier.", index_node)
        if itype.name == "bool":
            index = self.convert(index, I32, index_node)
        if write:
            self.mark_written(base_node)
        element = ctype.element
        return IRExpression(_id("expr"), "index", value_type=ir_type(element), operands=(base, index), location=self.location(node)), element

    def is_at(self, node: N) -> bool:
        return node.kind == "call" and node.callee.kind == "member" and node.callee.name == "at" and len(node.args) == 1 \
            and (self.static_type(node.callee.base) or CType("void")).is_vector

    def binary(self, node: N) -> tuple[IRExpression, CType]:
        for side in (node.left, node.right):
            kind = self.static_type(side)
            if kind is not None and not kind.is_arithmetic and not kind.is_array:
                self.refuse("PARSE_ERROR", f"L'opérateur {node.op} n'est pas défini pour {kind.describe()} (pas de surcharge d'opérateurs).", side)
        return super().binary(node)

    # -- calls ---------------------------------------------------------------------------------
    def call(self, node: N, statement: bool) -> tuple[IRExpression, CType]:
        callee = node.callee
        if callee.kind == "member":
            if self.is_at(node):
                return self.index(node, False)
            return self.method_call(node, statement)
        if callee.kind != "ident":
            return self.refuse("FUNCTION_POINTER_UNSUPPORTED", "Seuls les appels directs de fonctions sont pris en charge.", node)
        name = callee.name
        std = self.std_name(name, callee)
        if std is not None:
            return self.std_call(std, node, statement, True)
        if self.lookup(name) is not None:
            return self.refuse("PARSE_ERROR", f"'{name}' n'est pas une fonction.", node)
        if name in self.functions:
            return self.user_call(name, node, statement)
        if self.context is not None and name in self.context[0].methods:
            this = N("member", callee, base=N("this", callee), name=name)
            return self.method_call(N("call", node, callee=this, args=node.args), statement)
        if name in self.structs:
            info = self.struct(CType("struct", tag=name), node)
            return self.struct_value(info, node.args, "paren", node), CType("struct", tag=name)
        if name in _STD_FUNCTIONS or name in _MATH1 or name in _MATH2:
            if self.using_std:
                return self.std_call(name, node, statement, False)
            if name in ("swap", "min", "max", "sort", "reverse"):
                return self.refuse("UNDEFINED_SYMBOL", f"'{name}' n'est pas déclaré : écrivez std::{name} ou using namespace std;.", node)
        if name in ("printf", "puts", "putchar") and node.args and node.args[0].kind == "string":
            for arg in node.args[1:]:
                kind = self.static_type(arg)
                if kind is not None and not kind.is_arithmetic:
                    self.refuse("FORMAT_MISMATCH", f"printf ne reçoit pas de {kind.describe()}.", arg)
        return super().call(node, statement)

    def std_call(self, name: str, node: N, statement: bool, qualified: bool) -> tuple[IRExpression, CType]:
        loc = self.location(node)
        shown = f"std::{name}"
        if name in ("printf", "puts", "putchar", "exit"):
            return super().call(N("call", node, callee=N("ident", node.callee, name=name), args=node.args), statement)
        if name in _MATH1 or name in _MATH2 or name == "abs":
            return self.math(name, node)
        if name == "swap":
            self.require("utility", shown, node)
            return self.swap(node), VOID
        if name in ("min", "max"):
            self.require("minmax", shown, node)
            if len(node.args) != 2:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"{shown} est pris en charge avec deux valeurs.", node)
            a, ta = self.value(node.args[0])
            b, tb = self.value(node.args[1])
            ta, tb = ta.referent().plain(), tb.referent().plain()
            if ta != tb:
                self.refuse("PARSE_ERROR", f"{shown} reçoit {ta.describe()} et {tb.describe()} : g++ refuse deux types différents.", node,
                            "Convertissez l'une des deux valeurs (static_cast).")
            if not ta.is_arithmetic:
                self.refuse("PARSE_ERROR", f"{shown} de deux {ta.describe()} n'est pas pris en charge.", node)
            self.order_warning([a, b], node)
            if ta.is_float:
                if _has_call(a) or _has_call(b):
                    self.refuse("UNSUPPORTED_CONSTRUCT", f"{shown} de deux nombres décimaux calculés par des fonctions : rangez-les d'abord dans des variables.", node)
                # std::min(a, b) is (b < a) ? b : a, and std::max(a, b) is (a < b) ? b : a (NaN and -0.0 included)
                test = _binary("<", b, a, BOOL) if name == "min" else _binary("<", a, _clone(b), BOOL)
                if name == "min":
                    return IRExpression(_id("expr"), "conditional", value_type=ir_type(ta), operands=(test, _clone(b), _clone(a)), location=loc), ta
                return IRExpression(_id("expr"), "conditional", value_type=ir_type(ta), operands=(test, _clone(b), _clone(a)), location=loc), ta
            return _call(_member("std", name, None, loc), [a, b], ta, loc), ta
        if name in ("sort", "reverse"):
            self.require("algorithm", shown, node)
            return self.algorithm(name, node), VOID
        known = {"accumulate", "find", "count", "fill", "copy", "unique", "lower_bound", "upper_bound", "max_element", "min_element",
                 "to_string", "stoi", "getline", "move", "make_pair", "begin", "end", "iota", "next_permutation", "binary_search"}
        if name in known:
            return self.refuse("LIBRARY_UNSUPPORTED", f"{shown} n'est pas pris en charge.", node)
        return self.refuse("UNSUPPORTED_LIBRARY", f"{shown} n'est pas pris en charge.", node)

    def math(self, name: str, node: N) -> tuple[IRExpression, CType]:
        """The overloads of <cmath> and <cstdlib>: float gives float, an integer is converted to double."""
        loc = self.location(node)
        if name == "abs":
            self.require("abs", "std::abs", node)
            if len(node.args) != 1:
                self.refuse("PARSE_ERROR", "abs attend 1 argument.", node)
            value, kind = self.value(node.args[0])
            self.check_scalar(kind, I32, node)
            kind = kind.plain() if kind.is_float else promote(kind)
            if kind.is_unsigned:
                self.refuse("PARSE_ERROR", f"abs d'un entier non signé ({kind.describe()}) est ambigu en C++.", node)
            return _call(_member("math", "abs", None, loc), [self.convert(value, kind, node)], kind, loc), kind
        self.require("math.h", name, node)
        expected = 1 if name in _MATH1 else 2
        if len(node.args) != expected:
            self.refuse("PARSE_ERROR", f"{name} attend {expected} argument(s).", node)
        found = [self.value(a) for a in node.args]
        for _, kind in found:
            self.check_scalar(kind, F64, node)
        kind = F32 if all(k.name == "f32" for _, k in found) else F64
        args = [self.convert(v, kind, a) for (v, _), a in zip(found, node.args, strict=True)]
        self.order_warning(args, node)
        return _call(_member("math", name, None, loc), args, kind, loc), kind

    def swap(self, node: N) -> IRExpression:
        loc = self.location(node)
        if len(node.args) != 2:
            self.refuse("PARSE_ERROR", "std::swap attend 2 arguments.", node)
        a_node, b_node = node.args
        ta, tb = self.static_type(a_node), self.static_type(b_node)
        if a_node.kind == b_node.kind == "index" and _same_tree(a_node.base, b_node.base):
            base, ctype = self.value(a_node.base, write=True)
            self.mark_written(a_node.base)
            if not (ctype.is_vector or ctype.is_array):
                self.refuse("PARSE_ERROR", "std::swap d'éléments d'une valeur qui ne s'indexe pas.", node)
            i = self.converted(a_node.index, USIZE, "indice")
            j = self.converted(b_node.index, USIZE, "indice")
            if _has_call(i) or _has_call(j):
                self.refuse("UNSUPPORTED_CONSTRUCT", "std::swap d'éléments dont l'indice appelle une fonction : non pris en charge.", node)
            method = IRExpression(_id("expr"), "member", raw="swap", operator="vec", operands=(base,), location=loc)
            return IRExpression(_id("expr"), "call", callee="vec.swap", operator="&mut", value_type=ir_type(VOID), operands=(method, i, j), location=loc)
        if ta is None or tb is None:
            self.refuse("UNSUPPORTED_CONSTRUCT", "std::swap n'est pris en charge que sur des variables, des champs ou des éléments.", node)
        assert ta is not None and tb is not None
        if ta.plain() != tb.plain():
            self.refuse("PARSE_ERROR", f"std::swap de {ta.describe()} et {tb.describe()}.", node)
        first = self.lend(a_node, ta, True, "std::swap")
        second = self.lend(b_node, tb, True, "std::swap")
        self.check_aliasing([(first, "mut"), (second, "mut")], node)
        return _call(_member("std", "swap", None, loc), [first, second], VOID, loc)

    def algorithm(self, name: str, node: N) -> IRExpression:
        loc = self.location(node)
        shown = f"std::{name}"
        if len(node.args) != 2 or not all(a.kind == "call" and a.callee.kind == "member" and not a.args for a in node.args):
            return self.refuse("ITERATOR_UNSUPPORTED", f"{shown} n'est pris en charge que sur v.begin(), v.end() d'un vecteur.", node)
        first, last = node.args
        if (first.callee.name, last.callee.name) != ("begin", "end") or not _same_tree(first.callee.base, last.callee.base):
            return self.refuse("ITERATOR_UNSUPPORTED", f"{shown} n'est pris en charge que sur v.begin(), v.end() d'un même vecteur.", node)
        base, ctype = self.value(first.callee.base, write=True)
        if not ctype.is_vector:
            self.refuse("ITERATOR_UNSUPPORTED", f"{shown} n'est pris en charge que sur un std::vector.", node)
        self.mark_written(first.callee.base)
        assert ctype.element is not None
        if name == "sort" and not ctype.element.is_arithmetic:
            self.refuse("PARSE_ERROR", f"{shown} d'éléments sans opérateur < n'est pas pris en charge.", node)
        operation = "sort_float" if name == "sort" and ctype.element.is_float else name
        method = IRExpression(_id("expr"), "member", raw=operation, operator="vec", operands=(base,), location=loc)
        return IRExpression(_id("expr"), "call", callee=f"vec.{operation}", operator="&mut", value_type=ir_type(VOID), operands=(method,), location=loc)

    def user_call(self, name: str, node: N, statement: bool) -> tuple[IRExpression, CType]:
        signature = self.functions[name]
        loc = self.location(node)
        if name == "main":
            self.refuse("UNSUPPORTED_CONSTRUCT", "Appeler main n'est pas pris en charge.", node)
        definition = signature
        if not signature.defined:
            found = self.shared.signatures.get(name)
            if found is not None and found.module and found.module != self.path:
                definition = found
                if [t for _, t in found.params] != [t for _, t in signature.params] or found.ret != signature.ret:
                    self.refuse("PARSE_ERROR", f"La déclaration de '{name}' ne correspond pas à sa définition dans {found.module}.", node)
                self.imports.setdefault(found.module, set()).add(name)
        owner = definition.module or self.path
        args = self.arguments(name, owner, definition.params, self.defaults.get(name, []), node.args, node)
        if (owner, name) in self.shared.impure:
            self.effect_seen()
        if definition.ret.name == "void" and not statement:
            self.refuse("PARSE_ERROR", f"La fonction void '{name}' n'a pas de valeur.", node)
        callee = IRExpression(_id("expr"), "identifier", raw=name, location=loc)
        return _call(callee, args, definition.ret, loc), definition.ret

    def arguments(self, name: str, owner: str, params: list[tuple[str, CType]], defaults: list[N | None], args: list[N], at: N,
                  brace: bool = False) -> list[IRExpression]:
        """The arguments of a call: converted, lent to references, completed by the default values."""
        required = sum(1 for d in (defaults or [None] * len(params)) if d is None) if defaults else len(params)
        if len(args) > len(params) or len(args) < required:
            self.refuse("PARSE_ERROR", f"'{name}' attend {required if required == len(params) else f'de {required} à {len(params)}'} argument(s), "
                        f"{len(args)} donné(s).", at)
        writes = self.shared.writes(owner, name)
        values: list[tuple[IRExpression, str]] = []
        for number, (pname, ptype) in enumerate(params):
            what = f"argument '{pname}' de {name}"
            if number < len(args):
                arg = args[number]
                values.append(self.argument(arg, ptype, number < len(writes) and writes[number], what, brace))
            else:
                default = defaults[number]
                assert default is not None
                scopes, context = self.scopes, self.context
                self.scopes, self.context = [], None
                try:
                    values.append(self.argument(default, ptype, False, what, False))
                finally:
                    self.scopes, self.context = scopes, context
        self.check_aliasing(values, at)
        found = [v for v, _ in values]
        self.order_warning(found, at)
        return found

    def argument(self, arg: N, ptype: CType, writes: bool, what: str, brace: bool) -> tuple[IRExpression, str]:
        if ptype.is_array:
            return self.borrow(arg, ptype, writes, what), "mut" if writes else "shared"
        if ptype.ref == "mut":
            return self.lend(arg, ptype.referent(), True, what), "mut"
        if ptype.ref == "const":
            if arg.kind == "init_list" or not _is_place_node(arg):
                value = self.converted(arg, ptype.referent(), what)
            else:
                value, vtype = self.value(arg)
                if vtype.referent().plain() != ptype.referent().plain():
                    self.refuse("PARSE_ERROR", f"Une valeur de type {vtype.referent().describe()} est donnée là où {ptype.referent().describe()} est attendu ({what}).", arg)
            borrowed = IRExpression(_id("expr"), "unary", operator="&", value_type=ir_type(ptype), operands=(value,), location=value.location)
            return borrowed, "shared"
        if brace:
            return self.element(ptype, arg, True), "read"
        return self.converted(arg, ptype, what), "read"

    def lend(self, node: N, referent: CType, mutable: bool, what: str) -> IRExpression:
        """A place lent to a reference parameter: `&mut x`. A reference reaches a variable, an element or a field only."""
        if not _is_place_node(node):
            self.refuse("PARSE_ERROR", f"Une référence non const ne peut pas désigner une valeur temporaire ({what}).", node)
        root = node
        while root.kind in ("index", "paren", "member"):
            root = root.base if root.kind in ("index", "member") else root.operand
        if root.kind == "ident":
            var = self.lookup(root.name)
            if var is not None and var.kind == "global":
                self.refuse("REFERENCE_TO_GLOBAL", f"La variable globale '{root.name}' passée par référence n'est pas prise en charge ({what}).", node,
                            "Copiez-la dans une variable locale, puis recopiez le résultat.")
        place, ptype = self.lvalue(node)
        if ptype.referent().plain() != referent.plain():
            self.refuse("PARSE_ERROR", f"Une référence vers {referent.describe()} ne peut pas désigner une valeur de type {ptype.describe()} ({what}).", node)
        return IRExpression(_id("expr"), "unary", operator="&mut", value_type=ir_type(CType(referent.name, referent.element, tag=referent.tag, ref="mut")),
                            operands=(place,), location=place.location)

    def check_aliasing(self, values: list[tuple[IRExpression, str]], at: N, receiver: tuple[IRExpression, bool] | None = None) -> None:
        """Rust refuses a variable lent as modifiable while the same call uses it again."""
        uses: list[tuple[str, str]] = []
        for value, mode in values:
            if mode == "mut":
                root = _root_name(value.operands[0] if value.kind == "unary" and value.operands else value)
                if root:
                    uses.append((root, "mut"))
                    inner = value.operands[0] if value.kind == "unary" and value.operands else value
                    uses += [(n, "read") for n in _names(inner) if n != root]
                    continue
            uses += [(n, mode) for n in _names(value)]
        if receiver is not None:
            value, indexed = receiver
            root = _root_name(value)
            if root:
                for name, mode in uses:
                    if name == root and (mode != "read" or indexed):
                        self.refuse("BORROW_CONFLICT", f"'{root}' est modifié par cet appel et utilisé dans ses arguments : refusé par Rust.", at,
                                    "Rangez l'argument dans une variable avant l'appel.")
        lent = [name for name, mode in uses if mode == "mut"]
        for name in set(lent):
            if sum(1 for n, _ in uses if n == name) > 1:
                self.refuse("REFERENCE_ALIASING", f"'{name}' est passé à une référence et utilisé par un autre argument du même appel : refusé par Rust.", at,
                            "Copiez la valeur dans une autre variable.")

    def method_call(self, node: N, statement: bool) -> tuple[IRExpression, CType]:
        callee = node.callee
        loc = self.location(node)
        if callee.base.kind == "this":
            assert self.context is not None or self.refuse("PARSE_ERROR", "this hors d'une méthode.", node)
            info = self.context[0]  # type: ignore[index]
            receiver = IRExpression(_id("expr"), "identifier", raw="this", value_type=ir_type(CType("struct", tag=info.name)), location=loc)
            rtype = CType("struct", tag=info.name)
        else:
            rtype_static = self.static_type(callee.base)
            receiver, rtype = self.value(callee.base)
            if rtype_static is None:
                rtype_static = rtype
        rtype = rtype.referent()
        if rtype.is_vector:
            return self.vector_method(node, receiver, rtype, statement)
        if not rtype.is_struct:
            return self.refuse("PARSE_ERROR", f"'.{callee.name}()' sur une valeur de type {rtype.describe()}.", node)
        info = self.struct(rtype, node)
        method = info.methods.get(callee.name)
        if method is None:
            return self.refuse("UNDEFINED_SYMBOL", f"'{info.name}' n'a pas de méthode '{callee.name}'.", node)
        key = f"{info.name}::{method.name}"
        if not method.const:
            if callee.base.kind == "this":
                current = self.context[1] if self.context else None
                if current is not None and current.const:
                    self.refuse("PARSE_ERROR", f"La méthode const '{current.name}' appelle la méthode non const '{method.name}'.", node)
                self.effect_seen()
            elif _is_place_node(callee.base):
                if not self.writable(callee.base):
                    self.refuse("PARSE_ERROR", f"La méthode non const '{method.name}' est appelée sur une valeur const.", node)
                self.mark_written(callee.base)
        args = self.arguments(key, info.owner, method.params, method.defaults, node.args, node)
        if not method.const:
            self.check_aliasing([(a, "read") for a in args] if False else self.modes(args, method.params), node, (receiver, _indexed(receiver)))
        if (info.owner, key) in self.shared.impure:
            self.effect_seen()
        if method.ret.name == "void" and not statement:
            self.refuse("PARSE_ERROR", f"La méthode void '{method.name}' n'a pas de valeur.", node)
        target = IRExpression(_id("expr"), "member", raw=method.name, operator="method", operands=(receiver,), location=loc)
        return IRExpression(_id("expr"), "call", callee=f"method.{method.name}", operator=None if method.const else "&mut",
                            value_type=ir_type(method.ret), operands=(target, *args), location=loc), method.ret

    def modes(self, args: list[IRExpression], params: list[tuple[str, CType]]) -> list[tuple[IRExpression, str]]:
        found = []
        for value, (_, ptype) in zip(args, params, strict=False):
            mode = "mut" if ptype.ref == "mut" else "shared" if ptype.ref == "const" or ptype.is_array else "read"
            found.append((value, mode))
        return found

    def vector_method(self, node: N, receiver: IRExpression, ctype: CType, statement: bool) -> tuple[IRExpression, CType]:
        name = node.callee.name
        loc = self.location(node)
        element = ctype.element
        assert element is not None
        base_node = node.callee.base
        mutating = name in ("push_back", "emplace_back", "pop_back", "clear", "resize")

        def count(expected: int | tuple[int, ...]) -> None:
            allowed = (expected,) if isinstance(expected, int) else expected
            if len(node.args) not in allowed:
                self.refuse("PARSE_ERROR", f"{name} attend {' ou '.join(str(a) for a in allowed)} argument(s).", node)

        if name in _VECTOR_REFUSED:
            self.refuse("ITERATOR_UNSUPPORTED" if name in ("begin", "end", "insert", "erase", "rbegin", "rend", "cbegin", "cend") else "LIBRARY_UNSUPPORTED",
                        f"std::vector::{name} n'est pas pris en charge.", node)
        if mutating:
            if _is_place_node(base_node):
                if not self.writable(base_node):
                    self.refuse("PARSE_ERROR", f"{name} sur un vecteur const.", node)
                self.mark_written(base_node)
        args: list[IRExpression] = []
        result = VOID
        if name == "push_back":
            count(1)
            args = [self.element(element, node.args[0], False)]
            operation = "push"
        elif name == "emplace_back":
            if element.is_struct:
                args = [self.struct_value(self.struct(element, node), node.args, "paren", node)]
            else:
                count(1)
                args = [self.element(element, node.args[0], False)]
            operation = "push"
        elif name == "pop_back":
            count(0)
            operation = "pop"
        elif name == "size":
            count(0)
            operation, result = "len", USIZE
        elif name == "empty":
            count(0)
            operation, result = "is_empty", BOOL
        elif name == "clear":
            count(0)
            operation = "clear"
        elif name in ("back", "front"):
            count(0)
            operation, result = ("last" if name == "back" else "first"), element
        elif name == "resize":
            count((1, 2))
            size = self.converted(node.args[0], USIZE, "taille du vecteur")
            fill = self.element(element, node.args[1], False) if len(node.args) == 2 else self.value_init(element, node)
            args = [size, fill]
            operation = "resize"
        else:
            return self.refuse("UNSUPPORTED_LIBRARY", f"std::vector::{name} n'est pas pris en charge.", node)
        if mutating:
            self.check_aliasing([(a, "read") for a in args], node, (receiver, _indexed(receiver)))
        if result.name == "void" and not statement:
            self.refuse("PARSE_ERROR", f"{name}() n'a pas de valeur.", node)
        target = IRExpression(_id("expr"), "member", raw=operation, operator="vec", operands=(receiver,), location=loc)
        return IRExpression(_id("expr"), "call", callee=f"vec.{operation}", operator="&mut" if mutating else None,
                            value_type=ir_type(result), operands=(target, *args), location=loc), result

    # -- warnings ------------------------------------------------------------------------------
    def order_warning(self, parts: list[IRExpression], at: N, condition: IRExpression | None = None) -> None:
        if condition is not None:
            return
        effects = [p for p in parts if self.has_effect(p)]
        if len(effects) >= 2:
            self.report("EVALUATION_ORDER", "L'ordre d'évaluation de ces opérandes n'est pas fixé en C++ (gcc peut commencer par la droite) ; "
                        "Rust évalue de gauche à droite : les effets (affichage, variables globales) peuvent changer d'ordre.",
                        at, DiagnosticSeverity.WARNING, "Rangez chaque appel dans une variable avant de les combiner.")

    def has_effect(self, expr: IRExpression) -> bool:
        if expr.kind == "call":
            callee = expr.callee or ""
            if callee.startswith(("io.", "process.")) or expr.operator == "&mut":
                return True
            if expr.operands and expr.operands[0].kind == "member" and expr.operands[0].operator == "method":
                return True
            if callee in self.functions:
                return (self.owner(callee), callee) in self.shared.impure
            if "::" in callee:
                owner = next((s.owner for s in self.structs.values() if callee.startswith(f"{s.name}::")), self.path)
                return (owner, callee) in self.shared.impure
        if expr.kind == "unary" and expr.operator == "&mut":
            return True
        return any(self.has_effect(o) for o in expr.operands)


# -- helpers ---------------------------------------------------------------------------------------
def scalar_names() -> set[str]:
    return set(BITS) | {"f32", "f64", "void", "vec", "struct", "array", "ref", "auto"}


def _deref(expr: IRExpression, referent: CType) -> IRExpression:
    return IRExpression(_id("expr"), "unary", operator="*", value_type=ir_type(referent.plain()), operands=(expr,), location=expr.location)


def _clone(expr: IRExpression) -> IRExpression:
    """The same expression with new identifiers (it is written twice)."""
    return replace(expr, id=_id("expr"), operands=tuple(_clone(o) for o in expr.operands))


def _is_place(expr: IRExpression) -> bool:
    if expr.kind in ("identifier", "index", "member"):
        return True
    if expr.kind == "unary" and expr.operator == "*":
        return True
    return expr.kind == "call" and bool(expr.operands) and expr.operands[0].kind == "member" \
        and expr.operands[0].operator == "vec" and expr.operands[0].raw in ("last", "first")


def _is_place_node(node: N) -> bool:
    if node.kind == "paren":
        return _is_place_node(node.operand)
    if node.kind == "call":
        return bool(node.callee.kind == "member" and node.callee.name == "at")
    return node.kind in ("ident", "index", "member")


def _indexed(expr: IRExpression) -> bool:
    """A receiver reached through an index (IndexMut: no two-phase borrow in Rust)."""
    while expr.kind in ("member", "index", "unary"):
        if expr.kind == "index":
            return True
        expr = expr.operands[0]
    return False


def _root_name(expr: IRExpression) -> str | None:
    while expr.kind in ("index", "member") or expr.kind == "unary" and expr.operator in ("*", "&", "&mut", "clone", "iter", "iter_mut",
                                                                                         "iter_copied", "iter_cloned"):
        expr = expr.operands[0]
    return expr.raw if expr.kind == "identifier" else None


def _names(expr: IRExpression) -> set[str]:
    found = {expr.raw} if expr.kind == "identifier" and expr.raw not in ("format",) and "::" not in expr.raw else set()
    if expr.kind == "member" and expr.operator not in ("field", "vec", "method"):  # math.sqrt, limits.INT_MAX, io.print...
        return set()
    for operand in expr.operands:
        found |= _names(operand)
    return found


def _writes(body: tuple[IRStatement, ...], root: str) -> bool:
    """The body changes `root`: an assignment, a lending as modifiable, a method that changes it."""
    from languages.rust.generator import _assigned

    return root in _assigned(body)


def _same_tree(a: N, b: N) -> bool:
    """Two expressions written the same way, without calls (std::swap(v[i], v[j]) on one vector)."""
    if a.kind != b.kind:
        return False
    if a.kind == "call":
        return False
    for key in set(a.__dict__) | set(b.__dict__):
        if key in ("line", "col", "kind"):
            continue
        x, y = a.__dict__.get(key), b.__dict__.get(key)
        if isinstance(x, N) and isinstance(y, N):
            if not _same_tree(x, y):
                return False
        elif isinstance(x, list) or isinstance(y, list):
            if not isinstance(x, list) or not isinstance(y, list) or len(x) != len(y):
                return False
            if not all(_same_tree(i, j) if isinstance(i, N) and isinstance(j, N) else i == j for i, j in zip(x, y, strict=True)):
                return False
        elif x != y:
            return False
    return True


def _contains(target: CType, source: CType) -> bool:
    """Every value of the integer type `source` is a value of `target`."""
    if source.name == "bool":
        return True
    if target.name == "bool":
        return False
    sbits, tbits = BITS[source.name], BITS[target.name]
    if source.is_unsigned:
        return tbits > sbits or target.is_unsigned and tbits >= sbits
    return not target.is_unsigned and tbits >= sbits


def _contains_vector(ctype: CType) -> bool:
    if ctype.is_vector:
        return True
    return ctype.element is not None and _contains_vector(ctype.element)


def _contains_struct(ctype: CType, name: str | None) -> bool:
    if ctype.is_struct:
        return name is None or ctype.tag == name
    return ctype.element is not None and _contains_struct(ctype.element, name)


def _has_scalar(ctype: CType) -> bool:
    return ctype.is_arithmetic or ctype.is_array and ctype.element is not None and _has_scalar(ctype.element)


def _comparable(ctype: CType) -> bool:
    if ctype.is_arithmetic:
        return True
    return ctype.is_vector and ctype.element is not None and _comparable(ctype.element)


__all__ = ["CppLowerer", "Refused", "Struct", "parse_tree", "SourceLocation", "from_ir", "scalar", "I64", "_float", "_bool", "_cast", "_int"]
