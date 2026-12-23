"""Check and type the C tree, then write it as IR with every implicit rule of C made explicit.

What the IR receives:
- every expression carries its C type (`value_type`: i32, u64, f64, bool, array...);
- conversions are `unary` nodes with operator "as" (to an integer or a float type); a truth value
  is a comparison with zero; promotions and the usual arithmetic conversions are already applied;
- a compound assignment stays compound only when C and a plain `x op= e` agree on the types;
- array arguments are borrows: `unary` "&" or "&mut" (the parameter is written through);
  array parameters are typed `type:slice` or `type:slice_mut`;
- printf, puts and putchar become `io.print` with text pieces and `format` pieces; the C library
  functions become `math.*`, `stdlib.*`, and the constants of <limits.h> `limits.*`;
- a nested C block is a `condition` whose test is the literal true (a block in every language);
- a `switch` becomes a chain of conditions on a subject without side effects.
A construction whose meaning cannot be kept stops the translation with a diagnostic.
"""

from __future__ import annotations

import itertools
import math
import posixpath
import re
from dataclasses import dataclass, field, replace
from typing import NoReturn

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.ir.schema import (
    CURRENT_IR_VERSION,
    IRCondition,
    IRConstant,
    IRExpression,
    IRFunction,
    IRImport,
    IRImportBinding,
    IRLoop,
    IRModule,
    IRParameter,
    IRReturn,
    IRStatement,
    IRVariable,
    ProvenanceMetadata,
    generate_stable_id,
)

from .lexer import Directive, LexError, Token, tokenize, unescape
from .parser import STANDARD_TYPES, N, ParseFailure, Parser
from .types import BOOL, F64, I32, I64, U8, USIZE, VOID, BITS, CType, common, fits, from_ir, ir_type, literal_type, promote, scalar

ADAPTER_VERSION = "0.1.0"
PARSER_LABEL = "codetranslator-c-subset"
SYSTEM_HEADERS = frozenset({"stdio.h", "stdlib.h", "math.h", "stdbool.h", "limits.h", "stdint.h", "stddef.h"})
_MATH1 = frozenset({
    "sqrt", "fabs", "floor", "ceil", "round", "trunc", "exp", "log", "log10", "log2", "sin", "cos", "tan", "asin",
    "acos", "atan", "sinh", "cosh", "tanh", "cbrt",
})
_MATH2 = frozenset({"pow", "fmod", "atan2", "hypot", "fmin", "fmax"})
_ABS = {"abs": I32, "labs": I64, "llabs": I64}
_LIMITS = {
    "INT_MAX": "i32", "INT_MIN": "i32", "UINT_MAX": "u32", "LONG_MAX": "i64", "LONG_MIN": "i64", "ULONG_MAX": "u64",
    "LLONG_MAX": "i64", "LLONG_MIN": "i64", "ULLONG_MAX": "u64", "SHRT_MAX": "i32", "SHRT_MIN": "i32",
    "USHRT_MAX": "i32", "CHAR_MAX": "i32", "CHAR_MIN": "i32", "SCHAR_MAX": "i32", "SCHAR_MIN": "i32", "UCHAR_MAX": "i32",
    "CHAR_BIT": "i32",
}
_FLAGS = re.compile(r"%([-+ #0]*)(\d+)?(?:\.(\d*))?(hh|h|ll|l|z|j|t|L)?(.)?")


class Refused(Exception):
    """A construction outside the subset: the module is not translated."""

    def __init__(self, code: str, message: str, at: N | None, hint: str | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.at, self.hint = code, message, at, hint


@dataclass
class Signature:
    name: str
    ret: CType
    params: list[tuple[str, CType]]
    static: bool
    module: str  # path of the module that defines it ("" when only declared)
    line: int = 0
    prototyped: bool = True
    defined: bool = False


@dataclass
class Var:
    name: str
    ctype: CType
    kind: str  # local | param | global | constant
    written: bool = False
    known: int | float | bool | None = None  # C++: value of a constant local, when it is known


@dataclass
class Header:
    """A project header: its prototypes and macros, shared by the modules that include it."""

    path: str
    prototypes: list[N] = field(default_factory=list)
    macros: list[Directive] = field(default_factory=list)
    includes: list[tuple[str, bool, int]] = field(default_factory=list)  # (name, system, line)
    problem: tuple[str, str, int] | None = None
    structs: list[N] = field(default_factory=list)  # C++: structures defined in the header
    using: bool = False  # C++: the header says using namespace std;


@dataclass
class Shared:
    """What the modules of one project know of each other."""

    signatures: dict[str, Signature] = field(default_factory=dict)  # non-static functions, by name
    mutable: dict[tuple[str, str], list[bool]] = field(default_factory=dict)  # (module, function) -> written slices
    impure: set[tuple[str, str]] = field(default_factory=set)  # functions with an observable effect
    changed: bool = False
    paths: set[str] = field(default_factory=set)  # the modules of the project (C++: owners of header structures)

    def mark_impure(self, module: str, name: str) -> None:
        if (module, name) not in self.impure:
            self.impure.add((module, name))
            self.changed = True

    def writes(self, module: str, name: str) -> list[bool]:
        return self.mutable.get((module, name), [])

    def mark(self, module: str, name: str, index: int, count: int) -> None:
        current = self.mutable.setdefault((module, name), [False] * count)
        if not current[index]:
            current[index] = True
            self.changed = True


_ids = itertools.count()


def _id(kind: str) -> str:
    return f"{kind}_{next(_ids)}"


def parse_tree(source: str) -> tuple[list[N], list[Directive], list[tuple[int, str]], set[str]]:
    tokens, directives, comments = tokenize(source)
    parser = Parser(tokens)
    return parser.unit(), directives, comments, parser.used_types


class Lowerer:
    language = "c"
    char_type = I32  # type of a character constant: int in C, char in C++
    extension = ".c"

    def __init__(self, path: str, items: list[N], directives: list[Directive], comments: list[tuple[int, str]],
                 used_types: set[str], headers: dict[str, Header], shared: Shared, project: bool) -> None:
        self.path, self.items, self.directives, self.comments = path, items, directives, comments
        self.where = path  # file of the positions reported (a header, for what is lowered from it)
        self.used_types = used_types
        self.headers, self.shared, self.project = headers, shared, project
        self.diagnostics: list[Diagnostic] = []
        self.system: set[str] = set()
        self.local_headers: list[Header] = []
        self.macros: dict[str, tuple[N, int, CType | None, IRExpression | None]] = {}
        self.constants: list[IRConstant] = []
        self.globals: dict[str, Var] = {}
        self.functions: dict[str, Signature] = {}
        self.imports: dict[str, set[str]] = {}  # defining module -> names
        self.scopes: list[dict[str, Var]] = []
        self.current: Signature | None = None
        self.loops = 0
        self.values: dict[str, int | float | bool] = {}  # macros whose value is known

    # -- diagnostics ----------------------------------------------------------------------
    def location(self, at: N | None) -> SourceLocation | None:
        if at is None:
            return None
        position = SourcePosition(max(1, at.line), max(1, at.col))
        return SourceLocation(self.where, position, SourcePosition(position.line, position.column + 1), self.language)

    def report(self, code: str, message: str, at: N | None, severity: DiagnosticSeverity = DiagnosticSeverity.ERROR, hint: str | None = None) -> None:
        self.diagnostics.append(Diagnostic(code, message, severity, self.language, self.location(at), hint))

    def known_headers(self) -> frozenset[str]:
        return SYSTEM_HEADERS

    def refuse(self, code: str, message: str, at: N | None, hint: str | None = None) -> NoReturn:
        raise Refused(code, message, at, hint)

    # -- preprocessor ----------------------------------------------------------------------
    def directives_of_module(self) -> None:
        for directive in self.directives:
            if directive.name == "include":
                name, system = _include_name(directive)
                if name is None:
                    self.refuse("PREPROCESSOR_UNSUPPORTED", f"#include illisible : {directive.rest}", _at(directive))
                if system:
                    if name not in self.known_headers():
                        self.refuse("INCLUDE_UNSUPPORTED", f"<{name}> n'est pas pris en charge (en-têtes connus : "
                                    f"{', '.join(sorted(self.known_headers()))}).", _at(directive))
                    self.system.add(name)
                    continue
                header = self.find_header(name)
                if header is None:
                    self.refuse("IMPORT_UNRESOLVED", f"L'en-tête \"{name}\" est introuvable dans le projet.", _at(directive),
                                "Seuls les en-têtes du projet et ceux de la bibliothèque standard prise en charge sont lus.")
                if header.problem:
                    code, message, line = header.problem
                    self.refuse(code, f"{header.path} ligne {line} : {message}", _at(directive))
                for sub, sub_system, line in header.includes:
                    if sub_system:
                        if sub not in self.known_headers():
                            self.refuse("INCLUDE_UNSUPPORTED", f"{header.path} inclut <{sub}>, non pris en charge.", _at(directive))
                        self.system.add(sub)
                    else:
                        self.refuse("INCLUDE_UNSUPPORTED", f"{header.path} inclut \"{sub}\" : les en-têtes imbriqués ne sont pas pris en charge.", _at(directive))
                self.local_headers.append(header)
                for macro in header.macros:
                    self.define(macro, header.path)
                self.header_included(header)
            elif directive.name == "define":
                self.define(directive, None)
            elif directive.name == "pragma" and directive.rest.strip() == "once":
                continue
            else:
                self.refuse("PREPROCESSOR_UNSUPPORTED", f"#{directive.name} n'est pas pris en charge dans un fichier {self.extension} "
                            "(seuls #include et #define NOM valeur le sont).", _at(directive))

    def header_included(self, header: Header) -> None:
        """A hook for what a header brings besides prototypes and macros (C++: its structs)."""

    def find_header(self, name: str) -> Header | None:
        here = posixpath.dirname(self.path)
        for candidate in (posixpath.normpath(posixpath.join(here, name)), posixpath.normpath(name)):
            if candidate in self.headers:
                return self.headers[candidate]
        return None

    def tokens_of(self, text: str) -> tuple[list[Token], list[Directive], list[tuple[int, str]]]:
        return tokenize(text)

    def parser_of(self, tokens: list[Token]) -> Parser:
        return Parser(tokens)

    def define(self, directive: Directive, origin: str | None) -> None:
        match = re.match(r"([A-Za-z_]\w*)(\()?", directive.rest)
        if not match:
            self.refuse("PREPROCESSOR_UNSUPPORTED", f"#define illisible : {directive.rest}", _at(directive))
        assert match
        name = match.group(1)
        if match.group(2):
            self.refuse("MACRO_UNSUPPORTED", f"La macro avec paramètres '{name}' n'est pas prise en charge : écrivez une fonction.", _at(directive))
        body = directive.rest[len(name):].strip()
        if not body:
            self.refuse("MACRO_UNSUPPORTED", f"La macro '{name}' n'a pas de valeur : seules les constantes (#define NOM valeur) sont prises en charge.", _at(directive))
        if name in self.macros:
            self.refuse("MACRO_UNSUPPORTED", f"La macro '{name}' est définie deux fois.", _at(directive))
        try:
            tokens, inner, _ = self.tokens_of(body)
            parser = self.parser_of(tokens)
            expr = parser.expression()
            if parser.tok.kind != "eof" or inner:
                raise ParseFailure("MACRO_UNSUPPORTED", "", 0, 0)
        except (LexError, ParseFailure):
            self.refuse("MACRO_UNSUPPORTED", f"La valeur de la macro '{name}' n'est pas une expression : {body}", _at(directive))
        self.used_types |= parser.used_types
        relocated = _relocate(expr, directive.line)
        self.macros[name] = (relocated, directive.line, None, None)

    def macro_value(self, name: str, at: N) -> tuple[IRExpression, CType]:
        node, line, ctype, value = self.macros[name]
        if ctype is VOID and value is None:
            self.refuse("MACRO_UNSUPPORTED", f"La macro '{name}' se définit par elle-même.", at)
        if ctype is None or value is None:
            self.macros[name] = (node, line, VOID, None)  # guards against a macro that uses itself
            scopes, self.scopes = self.scopes, []
            try:
                value, ctype = self.value(node)
            finally:
                self.scopes = scopes
            if not self.is_constant(value):
                self.refuse("MACRO_UNSUPPORTED", f"La valeur de la macro '{name}' n'est pas une constante.", at)
            self.macros[name] = (node, line, ctype, value)
            known = self.constant(value)
            if known is not None:
                self.values[name] = known
            self.constants.append(IRConstant(_id("const"), name, value, ir_type(ctype), False, self.location(node)))
        assert value is not None and ctype is not None
        return _ident(name, ctype, at, self), ctype

    def constant(self, value: IRExpression) -> int | float | bool | None:
        return _constant(value, self.values)

    def is_constant(self, value: IRExpression) -> bool:
        """A value Rust accepts in a const or static item: literals, macros, and operators on them."""
        if value.kind == "identifier":
            return value.raw in self.macros
        if value.kind == "member":
            return value.operands[0].raw in ("limits", "math")
        if value.kind == "literal":
            return True
        if value.kind in ("unary", "binary", "array", "conditional"):
            return all(self.is_constant(o) for o in value.operands)
        return False

    def require(self, header: str, what: str, at: N) -> None:
        if header and header not in self.system:
            self.refuse("UNDEFINED_SYMBOL", f"'{what}' est utilisé sans #include <{header}>.", at)

    # -- module ----------------------------------------------------------------------------
    def check_used_types(self) -> None:
        for name in sorted(self.used_types):
            header = "stdbool.h" if name == "bool" else STANDARD_TYPES.get(name, ("", ""))[1]
            if name == "size_t" and not self.system & {"stdio.h", "stdlib.h", "stddef.h"}:
                self.refuse("UNDEFINED_SYMBOL", "'size_t' est utilisé sans #include <stddef.h>.", None)
            if header and header not in self.system:
                self.refuse("UNDEFINED_SYMBOL", f"'{name}' est utilisé sans #include <{header}>.", None)

    def declare_types(self) -> None:
        """A hook: the types a module defines (C++ structs), declared before its functions."""

    def lower_types(self) -> tuple:
        """A hook: the IR classes of the module (C++ structs)."""
        return ()

    def module(self) -> IRModule:
        self.directives_of_module()
        self.check_used_types()
        self.declare_types()
        for included in self.local_headers:
            for proto in included.prototypes:
                self.declare(proto, included.path)
        for item in self.items:
            if item.kind in ("function", "prototype"):
                self.declare(item, None)
        for item in self.items:
            if item.kind == "global":
                self.declare_global(item.decl)
        functions = []
        for item in self.items:
            if item.kind == "function":
                functions.append(self.function(item))
        classes = self.lower_types()
        for name, signature in self.functions.items():
            if not signature.defined:
                found = self.shared.signatures.get(name)
                if found is None or not found.module or found.module == self.path:
                    self.refuse("UNDEFINED_FUNCTION", f"La fonction '{name}' est déclarée mais définie nulle part"
                                f"{' dans le projet' if self.project else ' dans ce fichier'}.", _line_node(signature.line))
        variables, constants = [], list(self.constants)
        for item in self.items:
            if item.kind == "global":
                lowered = self.global_value(item.decl)
                if isinstance(lowered, IRConstant):
                    constants.append(lowered)
                else:
                    variables.append(lowered)
        imports = tuple(
            IRImport(
                _id("imp"), _relative(self.path, module), tuple(sorted(names)), import_kind="symbols",
                bindings=tuple(IRImportBinding(n, n) for n in sorted(names)),
            )
            for module, names in sorted(self.imports.items())
        )
        stem = posixpath.splitext(posixpath.basename(self.path))[0] or "module"
        return IRModule(
            id=generate_stable_id("module", stem, self.path), name=stem, path=self.path,
            provenance=ProvenanceMetadata(self.language, f"{self.language}-subset", self.adapter_version(), self.parser_label()),
            schema_version=CURRENT_IR_VERSION, imports=imports, constants=tuple(constants), variables=tuple(variables),
            functions=tuple(functions), classes=classes, comments=self.header_comments(),
            diagnostics=tuple(self.diagnostics),
        )

    def adapter_version(self) -> str:
        return ADAPTER_VERSION

    def parser_label(self) -> str:
        return PARSER_LABEL

    def header_comments(self) -> tuple[str, ...]:
        """Comments at the top of the file, before its first directive or declaration."""
        starts = [d.line for d in self.directives] + [(i.start.line if i.kind == "function" else i.line) - 1 for i in self.items]
        first = min(starts, default=10**9)
        return tuple(text for line, text in self.comments if text and line < first)[:20]

    def declare(self, item: N, origin: str | None) -> None:
        params = self.params(item)
        if item.ret.is_array:
            self.refuse("PARSE_ERROR", "Une fonction ne peut pas retourner un tableau.", item)
        if item.variadic:
            self.refuse("UNSUPPORTED_CONSTRUCT", f"La fonction variadique '{item.name}' n'est pas prise en charge.", item)
        if item.name == "main":
            if params or item.ret.name != "i32":
                self.refuse("UNSUPPORTED_CONSTRUCT", "Seule la forme int main(void) est prise en charge (pas d'arguments de ligne de commande).", item)
        if item.ret.const:
            setattr(item, "ret", item.ret.plain())  # noqa: B010 (a field of the node, set by the parser)
        prototyped = not (item.params and item.params[0].kind == "unprototyped")
        signature = Signature(item.name, item.ret.plain(), params, item.static, self.path if item.kind == "function" else "",
                              item.line, prototyped, item.kind == "function")
        known = self.functions.get(item.name)
        if known is not None:
            if known.ret != signature.ret or (known.prototyped and signature.prototyped and [t for _, t in known.params] != [t for _, t in params]):
                self.refuse("PARSE_ERROR", f"Déclarations incompatibles de la fonction '{item.name}'.", item)
            if known.defined and signature.defined:
                self.refuse("PARSE_ERROR", f"La fonction '{item.name}' est définie deux fois.", item)
            if signature.defined or not known.prototyped:
                signature.static = signature.static or known.static
                self.functions[item.name] = signature
            return
        if item.name in self.globals or item.name in self.macros or item.name in _LIMITS:
            self.refuse("NAME_CONFLICT", f"Le nom '{item.name}' est déjà utilisé.", item)
        self.functions[item.name] = signature

    def params(self, item: N) -> list[tuple[str, CType]]:
        result: list[tuple[str, CType]] = []
        for param in item.params:
            if param.kind == "unprototyped":
                continue
            ctype = self.declared_type(param.base, param.dims, None, param, parameter=True)
            if ctype.name == "void":
                self.refuse("PARSE_ERROR", f"Paramètre '{param.name}' de type void.", param)
            if any(name == param.name for name, _ in result):
                self.refuse("PARSE_ERROR", f"Paramètre '{param.name}' déclaré deux fois.", param)
            result.append((param.name, ctype))
        return result

    def declared_type(self, base: CType, dims: list[N | None], init: N | None, at: N, parameter: bool = False) -> CType:
        ctype = base.plain() if parameter else base
        if not dims:
            return ctype
        sizes: list[tuple[int | None, str | None]] = []
        for number, dim in enumerate(dims):
            if dim is None:
                if number == 0 and init is not None and init.kind == "string":
                    self.refuse("STRING_UNSUPPORTED", "Les chaînes de caractères dans des tableaux ne sont pas prises en charge.", init)
                if number == 0 and (parameter or init is not None and init.kind == "init_list"):
                    sizes.append((len(init.items) if init is not None and not parameter else None, None))
                    continue
                self.refuse("PARSE_ERROR", "La taille d'un tableau ne peut être omise que pour sa première dimension, "
                            "avec une liste { ... } ou pour un paramètre.", at)
            assert dim is not None
            value, kind = self.value(dim)
            size = self.constant(value)
            if size is None or not kind.is_integer:
                self.refuse("VLA_UNSUPPORTED", "La taille d'un tableau doit être une constante entière (les tableaux de taille variable ne sont pas pris en charge).", dim)
            assert isinstance(size, int)
            if size <= 0:
                self.refuse("PARSE_ERROR", "La taille d'un tableau doit être positive.", dim)
            text = dim.name if dim.kind == "ident" and dim.name in self.macros else None
            sizes.append((size, text))
        element = base.plain()
        if element.name in ("void", "bool") and element.name == "void":
            self.refuse("PARSE_ERROR", "Tableau d'éléments void.", at)
        for number, (size, text) in reversed(list(enumerate(sizes))):
            element = CType("array", element, None if parameter and number == 0 else size, text if not (parameter and number == 0) else None)
        return CType(element.name, element.element, element.size, element.size_text, base.const)

    # -- globals -----------------------------------------------------------------------------
    def declare_global(self, decl: N) -> None:
        if decl.flags["extern"]:
            self.refuse("EXTERN_UNSUPPORTED", f"La variable externe '{decl.name}' n'est pas prise en charge : "
                        "les variables globales partagées entre fichiers ne le sont pas.", decl)
        if decl.name in self.globals or decl.name in self.functions or decl.name in self.macros or decl.name in _LIMITS:
            self.refuse("NAME_CONFLICT", f"Le nom '{decl.name}' est déjà utilisé.", decl)
        ctype = self.declared_type(decl.base, decl.dims, decl.init, decl)
        if ctype.name == "void":
            self.refuse("PARSE_ERROR", f"Variable '{decl.name}' de type void.", decl)
        self.globals[decl.name] = Var(decl.name, ctype, "global")

    def global_value(self, decl: N) -> IRConstant | IRVariable:
        var = self.globals[decl.name]
        ctype = var.ctype
        self.scopes = []
        initializer = self.initial(ctype, decl.init, decl) if decl.init is not None else self.zero(ctype, decl)
        if decl.init is not None and not self.is_constant(initializer):
            self.refuse("PARSE_ERROR", f"La valeur initiale de la variable globale '{decl.name}' doit être une constante.", decl.init)
        exported = not decl.flags["static"]
        if ctype.const or (ctype.is_array and not var.written):
            if ctype.is_array and not ctype.const:
                return IRVariable(_id("var"), decl.name, ir_type(ctype.plain()), initializer, False, "module", self.location(decl), exported)
            return IRConstant(_id("const"), decl.name, initializer, ir_type(ctype.plain()), exported, self.location(decl))
        if ctype.is_array:
            self.refuse("GLOBAL_ARRAY_MUTATED", f"Le tableau global '{decl.name}' est modifié : non pris en charge "
                        "(passez-le en paramètre depuis une variable locale).", decl)
        return IRVariable(_id("var"), decl.name, ir_type(ctype), initializer, var.written, "module", self.location(decl), exported)

    # -- functions ------------------------------------------------------------------------------
    def function(self, item: N) -> IRFunction:
        signature = self.functions[item.name]
        self.current = signature
        self.scopes = [{}]
        parameters = []
        for (name, ctype), param in zip(signature.params, item.params, strict=False):
            if name in self.globals or name in self.macros:
                self.refuse("NAME_SHADOWING", f"Le paramètre '{name}' masque une variable ou une constante globale du même nom.", param)
            self.scopes[0][name] = Var(name, ctype, "param")
        writes = self.shared.writes(self.owner(item.name), item.name)
        body = self.statements(item.body.items, item.body)
        if self.falls_through(body):
            if item.name == "main":
                body = (*body, IRStatement(_id("stmt"), "return", return_stmt=IRReturn(_id("ret"), _int(0, I32))))
            elif signature.ret.name != "void":
                self.refuse("MISSING_RETURN", f"La fonction '{item.name}' peut se terminer sans return : en C la valeur est alors "
                            "indéfinie, Rust exige une valeur.", item, "Ajoutez un return à la fin de la fonction.")
        writes = self.shared.writes(self.owner(item.name), item.name)
        for number, (name, ctype) in enumerate(signature.params):
            mutable = ctype.is_array and number < len(writes) and writes[number]
            parameters.append(IRParameter(_id("param"), name, ir_type(ctype, mutable), location=self.location(item.params[number])))
        self.current = None
        doc = _doc_comment(self.comments, item.start.line)
        return IRFunction(
            _id("fn"), item.name, tuple(parameters), ir_type(signature.ret), body, False,
            exported=not signature.static and item.name != "main", docstring=doc, location=self.location(item),
        )

    def owner(self, name: str) -> str:
        signature = self.functions.get(name)
        if signature is not None and not signature.defined:
            found = self.shared.signatures.get(name)
            return found.module if found else ""
        return self.path

    def falls_through(self, body: tuple[IRStatement, ...]) -> bool:
        if not body:
            return True
        last = body[-1]
        if last.kind == "return":
            return False
        if last.kind == "expression" and last.expression is not None and _callee(last.expression) == "process.exit":
            return False
        if last.kind == "condition" and last.condition_stmt is not None:
            branch = last.condition_stmt
            if _is_block(branch):
                return self.falls_through(branch.consequent)
            return not branch.alternate or self.falls_through(branch.consequent) or self.falls_through(branch.alternate)
        if last.kind == "loop" and last.loop_stmt is not None:
            loop = last.loop_stmt
            endless = loop.condition is None or loop.condition.kind == "literal" and loop.condition.raw == "true"
            return not endless or _breaks(loop.body)
        return True

    # -- statements --------------------------------------------------------------------------------
    def statements(self, items: list[N], owner: N) -> tuple[IRStatement, ...]:
        result: list[IRStatement] = []
        for item in items:
            result.extend(self.statement(item))
        return tuple(result)

    def scoped(self, node: N) -> tuple[IRStatement, ...]:
        self.scopes.append({})
        try:
            items = node.items if node.kind == "block" else [node]
            return self.statements(items, node)
        finally:
            self.scopes.pop()

    def statement(self, node: N) -> list[IRStatement]:
        kind = node.kind
        loc = self.location(node)
        if kind == "empty":
            return []
        if kind == "block":
            inner = self.scoped(node)
            return [_block(inner, loc)] if inner else []
        if kind == "decl":
            return [self.declaration(d) for d in node.declarators]
        if kind == "expr":
            return self.effect(node.expr)
        if kind == "if":
            test = self.truth(node.cond)
            then = self.scoped(node.then)
            other = self.scoped(node.other) if node.other is not None else ()
            return [IRStatement(_id("stmt"), "condition", condition_stmt=IRCondition(_id("if"), test, then, other, loc), location=loc)]
        if kind in ("while", "do"):
            test = self.truth(node.cond)
            self.loops += 1
            try:
                body = self.scoped(node.body)
            finally:
                self.loops -= 1
            loop = IRLoop(_id("loop"), "while" if kind == "while" else "do_while", test, body=body, location=loc)
            return [IRStatement(_id("stmt"), "loop", loop_stmt=loop, location=loc)]
        if kind == "for":
            return [self.for_loop(node)]
        if kind == "return":
            return [self.return_statement(node)]
        if kind in ("break", "continue"):
            if not self.loops:
                self.refuse("PARSE_ERROR", f"'{kind}' en dehors d'une boucle.", node)
            return [IRStatement(_id("stmt"), kind, location=loc)]
        if kind == "switch":
            return self.switch(node)
        return self.refuse("UNSUPPORTED_CONSTRUCT", f"Instruction non prise en charge : {kind}.", node)

    def for_loop(self, node: N) -> IRStatement:
        loc = self.location(node)
        self.scopes.append({})
        try:
            init: IRStatement | None = None
            if node.init is not None:
                found = [self.declaration(d) for d in node.init.declarators] if node.init.kind == "decl" else self.effect(node.init.expr)
                init = found[0] if len(found) == 1 else _block(tuple(found), loc) if found else None
            test = self.truth(node.cond) if node.cond is not None else None
            update: IRStatement | None = None
            if node.update is not None:
                steps = self.effect(node.update)
                update = steps[0] if len(steps) == 1 else _block(tuple(steps), loc) if steps else None
            self.loops += 1
            try:
                body = self.scoped(node.body)
            finally:
                self.loops -= 1
        finally:
            self.scopes.pop()
        loop = IRLoop(_id("loop"), "for", test, init_stmt=init, update_stmt=update, body=body, location=loc)
        return IRStatement(_id("stmt"), "loop", loop_stmt=loop, location=loc)

    def return_statement(self, node: N) -> IRStatement:
        assert self.current is not None
        loc = self.location(node)
        ret = self.current.ret
        if node.value is None:
            if ret.name != "void":
                self.refuse("MISSING_RETURN", "return sans valeur dans une fonction qui en retourne une.", node)
            return IRStatement(_id("stmt"), "return", return_stmt=IRReturn(_id("ret"), None, loc), location=loc)
        if ret.name == "void":
            self.refuse("PARSE_ERROR", "return avec une valeur dans une fonction void.", node)
        value = self.converted(node.value, ret, "valeur retournée")
        return IRStatement(_id("stmt"), "return", return_stmt=IRReturn(_id("ret"), value, loc), location=loc)

    def switch(self, node: N) -> list[IRStatement]:
        subject, kind = self.value(node.subject)
        if not kind.is_integer and kind.name != "bool":
            self.refuse("SWITCH_UNSUPPORTED", "Le switch porte sur une valeur entière.", node.subject)
        if _has_call(subject):
            self.refuse("SWITCH_UNSUPPORTED", "Un switch sur une expression qui appelle une fonction n'est pas pris en charge : "
                        "rangez sa valeur dans une variable.", node.subject)
        kind = promote(kind)
        subject = self.convert(subject, kind, node.subject)
        arms: list[tuple[list[IRExpression] | None, tuple[IRStatement, ...], N]] = []
        pending: list[N | None] = []
        seen: set[int] = set()
        for number, group in enumerate(node.groups):
            pending.extend(group.labels)
            last = number == len(node.groups) - 1
            if not group.items and not last:
                continue
            items = list(group.items)
            if items and items[-1].kind == "break":
                items.pop()
            elif not last and not (items and items[-1].kind in ("return", "continue")):
                self.refuse("SWITCH_FALLTHROUGH", "Un case continue dans le suivant sans break : non pris en charge.", group,
                            "Terminez chaque case par break ou return.")
            for item in items:
                if item.kind == "decl":
                    self.refuse("SWITCH_UNSUPPORTED", "Déclaration directement dans un case : placez-la dans un bloc { }.", item)
                if _contains_switch_break(item):
                    self.refuse("SWITCH_UNSUPPORTED", "break au milieu d'un case : seul le break final est pris en charge.", item)
            values: list[IRExpression] | None = []
            for label in pending:
                if label is None:
                    values = None
                    continue
                value, label_type = self.value(label)
                constant = self.constant(value)
                if not isinstance(constant, int) or not label_type.is_integer:
                    self.refuse("SWITCH_UNSUPPORTED", "Une étiquette case doit être une constante entière.", label)
                if constant in seen:
                    self.refuse("PARSE_ERROR", f"Étiquette case {constant} en double.", label)
                seen.add(constant)
                if values is not None:
                    values.append(self.convert(value, kind, label))
            pending = []
            body = self.scoped(N("block", group, items=items))
            arms.append((values, body, group))
        default = next((body for values, body, _ in arms if values is None), ())
        chain: tuple[IRStatement, ...] = default
        for values, body, group in reversed([a for a in arms if a[0] is not None]):
            assert values is not None
            if not values:
                continue
            tests = [_binary("==", subject, value, BOOL) for value in values]
            test = tests[0]
            for other in tests[1:]:
                test = _binary("||", test, other, BOOL)
            loc = self.location(group)
            chain = (IRStatement(_id("stmt"), "condition", condition_stmt=IRCondition(_id("if"), test, body, chain, loc), location=loc),)
        return list(chain)

    def declaration(self, decl: N) -> IRStatement:
        loc = self.location(decl)
        name = decl.name
        if name in self.globals or name in self.macros or name in self.functions:
            self.refuse("NAME_SHADOWING", f"La variable locale '{name}' masque un nom global du module.", decl,
                        "Renommez la variable locale.")
        if name in self.scopes[-1]:
            self.refuse("PARSE_ERROR", f"'{name}' est déclaré deux fois dans le même bloc.", decl)
        ctype = self.declared_type(decl.base, decl.dims, decl.init, decl)
        if ctype.name == "void":
            self.refuse("PARSE_ERROR", f"Variable '{name}' de type void.", decl)
        if decl.init is not None:
            initializer: IRExpression | None = self.initial(ctype, decl.init, decl)
        elif ctype.is_array:
            initializer = self.zero(ctype, decl)
            self.report("UNINITIALIZED_ARRAY", f"Le tableau '{name}' n'est pas initialisé en C : ses éléments valent zéro en Rust.",
                        decl, DiagnosticSeverity.INFO)
        else:
            initializer = None
        self.scopes[-1][name] = Var(name, ctype, "local")
        variable = IRVariable(_id("var"), name, ir_type(ctype.plain()), initializer, not ctype.const, "local", loc)
        return IRStatement(_id("stmt"), "declaration", variable_decl=variable, location=loc)

    def initial(self, ctype: CType, init: N, at: N) -> IRExpression:
        if ctype.is_array:
            assert ctype.element is not None and ctype.size is not None
            if init.kind == "string":
                self.refuse("STRING_UNSUPPORTED", "Les chaînes de caractères dans des tableaux ne sont pas prises en charge.", init)
            if init.kind != "init_list":
                self.refuse("PARSE_ERROR", "Un tableau s'initialise avec une liste { ... }.", init)
            if len(init.items) > ctype.size:
                self.refuse("PARSE_ERROR", f"Trop de valeurs pour un tableau de {ctype.size} éléments.", init)
            items = [self.initial(ctype.element, item, item) for item in init.items]
            if all(_is_zero(item) for item in items):
                return self.zero(ctype, at)
            missing = ctype.size - len(items)
            if missing > 64:
                self.refuse("UNSUPPORTED_CONSTRUCT", "Tableau initialisé en partie avec plus de 64 éléments implicites : non pris en charge.", init)
            items += [self.zero(ctype.element, at) for _ in range(missing)]
            return IRExpression(_id("expr"), "array", value_type=ir_type(ctype.plain()), operands=tuple(items), location=self.location(init))
        if init.kind == "init_list":
            if len(init.items) != 1 or init.items[0].kind == "init_list":
                self.refuse("PARSE_ERROR", "Une variable simple s'initialise avec une seule valeur.", init)
            init = init.items[0]
        return self.converted(init, ctype.plain(), "valeur initiale")

    def zero(self, ctype: CType, at: N) -> IRExpression:
        if ctype.is_array:
            assert ctype.element is not None
            fill = self.zero(ctype.element, at)
            return IRExpression(_id("expr"), "array", operator="fill", value_type=ir_type(ctype.plain()), operands=(fill,), location=self.location(at))
        if ctype.name == "bool":
            return _bool(False)
        return _float("0.0", ctype) if ctype.is_float else _int(0, ctype.plain())

    # -- effects (expression statements) ---------------------------------------------------------
    def effect(self, node: N) -> list[IRStatement]:
        loc = self.location(node)
        kind = node.kind
        if kind == "paren":
            return self.effect(node.operand)
        if kind == "comma":
            return self.effect(node.left) + self.effect(node.right)
        if kind == "assign":
            return [self.assignment(node.target, node.op, node.value, node)]
        if kind in ("prefix", "postfix"):
            one = N("number", node, text="1")
            return [self.assignment(node.operand, "+=" if node.op == "++" else "-=", one, node)]
        if kind == "cast" and node.ctype.name == "void":
            return self.effect(node.operand)
        value, _ = self.value(node, statement=True)
        if not _has_call(value):
            return []  # an expression without effect: nothing to translate
        return [IRStatement(_id("stmt"), "expression", expression=value, location=loc)]

    def assignment(self, target_node: N, op: str, value_node: N, at: N) -> IRStatement:
        loc = self.location(at)
        target, ttype = self.lvalue(target_node)
        if op == "=":
            value = self.converted(value_node, ttype, "valeur affectée")
            return IRStatement(_id("stmt"), "assignment", target=target, operator="=", expression=value, location=loc)
        binary = op[:-1]
        right, rtype = self.value(value_node)
        if ttype.name == "bool" or rtype.is_array:
            self.refuse("UNSUPPORTED_CONSTRUCT", f"'{op}' sur ce type n'est pas pris en charge.", at)
        if binary in ("<<", ">>"):
            if not ttype.is_integer or not rtype.is_integer:
                self.refuse("PARSE_ERROR", "Décalage d'une valeur non entière.", at)
            ctype = promote(ttype)
            right = self.convert(right, promote(rtype), value_node)
        else:
            if binary in ("%", "&", "|", "^") and (ttype.is_float or rtype.is_float):
                self.refuse("PARSE_ERROR", f"'{binary}' exige des entiers.", at)
            ctype = common(ttype, rtype)
            right = self.convert(right, ctype, value_node)
        self.order_warning([target, right], at)
        if ctype.name == ttype.name and not ttype.is_unsigned:
            return IRStatement(_id("stmt"), "assignment", target=target, operator=op, expression=right, location=loc)
        if _has_call(target):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"'{op}' sur une cible qui appelle une fonction n'est pas pris en charge.", at)
        current = self.convert(_read(target, ttype), ctype, target_node)
        combined = _binary(binary, current, right, ctype)
        value = self.convert(combined, ttype, at)
        return IRStatement(_id("stmt"), "assignment", target=target, operator="=", expression=value, location=loc)

    def lvalue(self, node: N) -> tuple[IRExpression, CType]:
        if node.kind == "paren":
            return self.lvalue(node.operand)
        if node.kind == "ident":
            var = self.lookup(node.name)
            if var is None:
                if node.name in self.macros or node.name in _LIMITS:
                    self.refuse("PARSE_ERROR", f"'{node.name}' est une constante : affectation impossible.", node)
                if node.name in self.functions:
                    self.refuse("PARSE_ERROR", f"'{node.name}' est une fonction : affectation impossible.", node)
                self.refuse("UNDEFINED_SYMBOL", f"'{node.name}' n'est pas déclaré.", node)
            assert var is not None
            if var.ctype.is_array:
                self.refuse("PARSE_ERROR", f"Un tableau ne s'affecte pas en entier ('{node.name}').", node)
            if var.ctype.const:
                self.refuse("PARSE_ERROR", f"'{node.name}' est const : affectation impossible.", node)
            var.written = True
            if var.kind == "global":
                self.globals[node.name].written = True
                self.effect_seen()
            return _ident(node.name, var.ctype, node, self), var.ctype.plain()
        if node.kind == "index":
            expr, ctype = self.value(node, write=True)
            if ctype.is_array:
                self.refuse("PARSE_ERROR", "Un tableau ne s'affecte pas en entier.", node)
            return expr, ctype
        return self.refuse("PARSE_ERROR", "Cette expression ne peut pas recevoir une valeur.", node)

    # -- values ------------------------------------------------------------------------------------
    def lookup(self, name: str) -> Var | None:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return self.globals.get(name)

    def truth(self, node: N) -> IRExpression:
        value, ctype = self.value(node)
        return self.to_bool(value, ctype, node)

    def to_bool(self, value: IRExpression, ctype: CType, at: N) -> IRExpression:
        if ctype.name == "bool":
            return value
        if ctype.is_array:
            self.refuse("PARSE_ERROR", "Un tableau n'a pas de valeur de vérité.", at)
        constant = _constant(value)
        if constant is not None:
            return _bool(constant != 0)
        zero = _float("0.0", ctype) if ctype.is_float else _int(0, ctype)
        return _binary("!=", value, zero, BOOL)

    def converted(self, node: N, ctype: CType, what: str) -> IRExpression:
        value, source = self.value(node)
        if source.is_array or ctype.is_array:
            self.refuse("PARSE_ERROR", f"Tableau inattendu ({what}).", node)
        if source.name == "void":
            self.refuse("PARSE_ERROR", f"Une fonction void n'a pas de valeur ({what}).", node)
        return self.convert(value, ctype, node)

    def convert(self, value: IRExpression, ctype: CType, at: N) -> IRExpression:
        source = from_ir(value.value_type)
        assert source is not None
        target = ctype.plain()
        if source.name == target.name:
            return value
        if target.name == "bool":
            return self.to_bool(value, source, at)
        constant = _constant(value)
        if isinstance(constant, int) and not isinstance(constant, bool) and target.is_integer and fits(constant, target):
            return replace(value, value_type=ir_type(target))
        if isinstance(constant, int) and not isinstance(constant, bool) and target.is_float and abs(constant) <= 2 ** 53:
            return _float(f"{constant}.0", target, value.location)
        if source.name == "bool" and target.is_float:
            value = _cast(value, I32)
        return _cast(value, target)

    def value(self, node: N, statement: bool = False, write: bool = False) -> tuple[IRExpression, CType]:
        kind = node.kind
        loc = self.location(node)
        if kind == "paren":
            return self.value(node.operand)
        if kind == "number":
            return self.number(node)
        if kind == "char":
            try:
                text = unescape(node.text)
            except ValueError as exc:
                return self.refuse("PARSE_ERROR", f"Caractère invalide : {exc}.", node)
            if len(text) != 1 or ord(text) > 127:
                self.refuse("CHAR_UNSUPPORTED", "Seuls les caractères ASCII simples sont pris en charge entre apostrophes.", node)
            char = self.char_type
            return IRExpression(_id("expr"), "literal", raw=text, value_type=ir_type(char), literal_type="char", location=loc), char
        if kind == "bool":
            self.require("stdbool.h", "true" if node.value else "false", node)
            return _bool(node.value), BOOL
        if kind == "string":
            return self.refuse("STRING_UNSUPPORTED", "Les chaînes ne sont prises en charge que dans printf et puts.", node)
        if kind == "ident":
            return self.identifier(node)
        if kind == "unary":
            return self.unary(node)
        if kind == "binary":
            return self.binary(node)
        if kind == "ternary":
            test = self.truth(node.cond)
            then, a = self.value(node.then)
            other, b = self.value(node.other)
            if a.is_array or b.is_array or "void" in (a.name, b.name):
                self.refuse("UNSUPPORTED_CONSTRUCT", "Opérandes de ?: non pris en charge.", node)
            ctype = BOOL if a.name == b.name == "bool" else common(a, b)
            self.order_warning([then, other], node, condition=test)
            expr = IRExpression(_id("expr"), "conditional", value_type=ir_type(ctype),
                                operands=(test, self.convert(then, ctype, node.then), self.convert(other, ctype, node.other)), location=loc)
            return expr, ctype
        if kind == "cast":
            target = node.ctype.plain()
            value, source = self.value(node.operand)
            if source.is_array or source.name == "void":
                self.refuse("PARSE_ERROR", "Conversion impossible de cette valeur.", node)
            if target.name == "void":
                self.refuse("UNSUPPORTED_CONSTRUCT", "(void) n'est pris en charge que devant une instruction.", node)
            if source.name == target.name:
                return value, target
            return self.convert(value, target, node), target
        if kind == "sizeof_type":
            ctype = node.ctype.plain()
            if ctype.name == "void":
                self.refuse("PARSE_ERROR", "sizeof(void) n'est pas défini.", node)
            return _int(_bytes(ctype), USIZE), USIZE
        if kind == "sizeof_expr":
            inner = node.operand.operand if node.operand.kind == "paren" else node.operand
            if inner.kind == "ident":
                var = self.lookup(inner.name)
                if var is not None and var.kind == "param" and var.ctype.is_array:
                    self.refuse("SIZEOF_ARRAY_PARAMETER", f"sizeof({inner.name}) donne en C la taille d'un pointeur, pas celle du tableau : "
                                "non pris en charge.", node, "Passez la longueur du tableau en paramètre.")
            _, ctype = self.value(node.operand)
            return _int(_bytes(ctype), USIZE), USIZE
        if kind == "index":
            return self.index(node, write)
        if kind == "call":
            return self.call(node, statement)
        if kind in ("assign",):
            return self.refuse("ASSIGNMENT_IN_EXPRESSION", "Une affectation utilisée comme valeur n'est pas prise en charge : "
                               "écrivez-la comme une instruction.", node)
        if kind in ("prefix", "postfix"):
            return self.refuse("INCREMENT_IN_EXPRESSION", f"{node.op} utilisé à l'intérieur d'une expression n'est pas pris en charge : "
                               "écrivez-le comme une instruction.", node)
        if kind == "comma":
            return self.refuse("COMMA_UNSUPPORTED", "L'opérateur virgule n'est pris en charge qu'entre des instructions.", node)
        if kind == "init_list":
            return self.refuse("PARSE_ERROR", "Liste { ... } inattendue.", node)
        return self.refuse("UNSUPPORTED_CONSTRUCT", f"Expression non prise en charge : {kind}.", node)

    def number(self, node: N) -> tuple[IRExpression, CType]:
        text = node.text
        loc = self.location(node)
        lowered = text.lower()
        is_hex = lowered.startswith("0x")
        if not is_hex and ("." in text or "e" in lowered) or is_hex and "p" in lowered:
            if is_hex:
                self.refuse("UNSUPPORTED_CONSTRUCT", "Les flottants hexadécimaux ne sont pas pris en charge.", node)
            body = lowered.rstrip("fl")
            suffix = lowered[len(body):]
            if suffix == "l":
                self.refuse("LONG_DOUBLE_UNSUPPORTED", "long double n'a pas d'équivalent en Rust.", node)
            try:
                number = float(body)
            except ValueError:
                return self.refuse("PARSE_ERROR", f"Nombre invalide : {text}.", node)
            if math.isinf(number):
                self.refuse("PARSE_ERROR", f"Nombre trop grand : {text}.", node)
            if suffix not in ("", "f"):
                self.refuse("PARSE_ERROR", f"Suffixe invalide : {text}.", node)
            if suffix == "f":  # a float constant is rounded once, from its decimal text
                f32 = scalar("f32")
                return IRExpression(_id("expr"), "literal", raw=repr(number), value_type=ir_type(f32), literal_type="float", location=loc), f32
            return _float(repr(number), F64, loc), F64
        match = re.fullmatch(r"(0[xX][0-9a-fA-F]+|0[0-7]*|[1-9]\d*)([uUlL]*)", text)
        if not match or len(match.group(2)) > 3 or match.group(2).lower() not in ("", "u", "l", "ul", "lu", "ll", "ull", "llu"):
            return self.refuse("PARSE_ERROR", f"Nombre invalide : {text}.", node)
        digits, suffix = match.group(1), match.group(2).lower()
        value = int(digits, 16) if is_hex else int(digits, 8) if digits.startswith("0") and len(digits) > 1 else int(digits)
        ctype = literal_type(value, suffix, not is_hex and not (digits.startswith("0") and len(digits) > 1))
        if ctype is None:
            return self.refuse("PARSE_ERROR", f"Entier trop grand : {text}.", node)
        return _int(value, ctype, loc), ctype

    def identifier(self, node: N) -> tuple[IRExpression, CType]:
        name = node.name
        var = self.lookup(name)
        if var is not None:
            return _ident(name, var.ctype, node, self), var.ctype
        if name in self.macros:
            return self.macro_value(name, node)
        if name in _LIMITS:
            self.require("limits.h", name, node)
            ctype = scalar(_LIMITS[name])
            return _member("limits", name, ctype, self.location(node)), ctype
        if name in ("M_PI", "M_E"):
            self.require("math.h", name, node)
            return _member("math", name, F64, self.location(node)), F64
        if name in ("EXIT_SUCCESS", "EXIT_FAILURE"):
            self.require("stdlib.h", name, node)
            return _int(0 if name == "EXIT_SUCCESS" else 1, I32, self.location(node)), I32
        if name == "NULL":
            return self.refuse("POINTER_UNSUPPORTED", "NULL est un pointeur : non pris en charge.", node)
        if name in self.functions:
            return self.refuse("FUNCTION_POINTER_UNSUPPORTED", f"La fonction '{name}' utilisée comme valeur (pointeur de fonction) n'est pas prise en charge.", node)
        return self.refuse("UNDEFINED_SYMBOL", f"'{name}' n'est pas déclaré.", node)

    def unary(self, node: N) -> tuple[IRExpression, CType]:
        op = node.op
        loc = self.location(node)
        if op == "!":
            test = self.truth(node.operand)
            constant = _constant(test)
            if isinstance(constant, bool):
                return _bool(not constant), BOOL
            return IRExpression(_id("expr"), "unary", operator="!", value_type=ir_type(BOOL), operands=(test,), location=loc), BOOL
        operand, ctype = self.value(node.operand)
        if not ctype.is_arithmetic:
            self.refuse("PARSE_ERROR", f"'{op}' sur une valeur non numérique.", node)
        if op == "~" and ctype.is_float:
            self.refuse("PARSE_ERROR", "'~' exige un entier.", node)
        result = promote(ctype)
        operand = self.convert(operand, result, node)
        if op == "+":
            return operand, result
        constant = _constant(operand)
        if op == "-" and isinstance(constant, int) and not isinstance(constant, bool) and fits(-constant, result) and not result.is_unsigned:
            return _int(-constant, result, loc), result
        if op == "-" and isinstance(constant, float):
            return _float(repr(-constant), result, loc), result
        return IRExpression(_id("expr"), "unary", operator=op, value_type=ir_type(result), operands=(operand,), location=loc), result

    def binary(self, node: N) -> tuple[IRExpression, CType]:
        op = node.op
        if node.left.kind == "sizeof_expr" and op == "/":
            length = self.array_length(node)
            if length is not None:
                return length, USIZE
        if op in ("&&", "||"):
            left, right = self.truth(node.left), self.truth(node.right)
            return _binary(op, left, right, BOOL, self.location(node)), BOOL
        left, a = self.value(node.left)
        right, b = self.value(node.right)
        for side, kind in ((node.left, a), (node.right, b)):
            if not kind.is_arithmetic:
                self.refuse("PARSE_ERROR", f"Opérande de '{op}' non numérique ({kind.describe()}).", side)
        self.order_warning([left, right], node)
        if op in ("<<", ">>"):
            if a.is_float or b.is_float:
                self.refuse("PARSE_ERROR", "Décalage d'une valeur non entière.", node)
            ctype = promote(a)
            return _binary(op, self.convert(left, ctype, node.left), self.convert(right, promote(b), node.right), ctype, self.location(node)), ctype
        if op in ("%", "&", "|", "^") and (a.is_float or b.is_float):
            self.refuse("PARSE_ERROR", f"'{op}' exige des entiers.", node)
        ctype = common(a, b)
        left, right = self.convert(left, ctype, node.left), self.convert(right, ctype, node.right)
        if op in ("==", "!=", "<", ">", "<=", ">="):
            if a.is_unsigned != b.is_unsigned and not (a.is_float or b.is_float) and ctype.is_unsigned:
                self.report("SIGNED_UNSIGNED_COMPARISON", "Comparaison entre entiers signé et non signé : la valeur signée est convertie "
                            "en non signée, comme en C (-1 devient très grand).", node, DiagnosticSeverity.INFO)
            return _binary(op, left, right, BOOL, self.location(node)), BOOL
        return _binary(op, left, right, ctype, self.location(node)), ctype

    def array_length(self, node: N) -> IRExpression | None:
        """sizeof(a) / sizeof(a[0]) and sizeof(a) / sizeof(T): the length of the array a."""
        inner = node.left.operand.operand if node.left.operand.kind == "paren" else node.left.operand
        if inner.kind != "ident":
            return None
        var = self.lookup(inner.name)
        if var is None or not var.ctype.is_array:
            return None
        if var.kind == "param":
            self.refuse("SIZEOF_ARRAY_PARAMETER", f"sizeof({inner.name}) donne en C la taille d'un pointeur, pas celle du tableau : "
                        "non pris en charge.", node, "Passez la longueur du tableau en paramètre.")
        right = node.right
        element = var.ctype.element
        assert element is not None
        if right.kind == "sizeof_type":
            same = right.ctype.plain() == element.plain()
        elif right.kind == "sizeof_expr":
            index = right.operand.operand if right.operand.kind == "paren" else right.operand
            same = index.kind == "index" and index.base.kind == "ident" and index.base.name == inner.name
        else:
            return None
        if not same:
            return None
        base = _ident(inner.name, var.ctype, inner, self)
        length = IRExpression(_id("expr"), "member", raw="len", value_type=None, operands=(base,), location=self.location(inner))
        return IRExpression(_id("expr"), "call", callee=f"{inner.name}.len", value_type=ir_type(USIZE), operands=(length,), location=self.location(node))

    def index(self, node: N, write: bool) -> tuple[IRExpression, CType]:
        base, ctype = self.value(node.base, write=write)
        if not ctype.is_array:
            self.refuse("PARSE_ERROR", "Seul un tableau peut être indexé.", node)
        assert ctype.element is not None
        index, itype = self.value(node.index)
        if not itype.is_integer and itype.name != "bool":
            self.refuse("PARSE_ERROR", "L'indice d'un tableau doit être un entier.", node.index)
        if itype.name == "bool":
            index, itype = self.convert(index, I32, node.index), I32
        if write:
            root = node.base
            while root.kind in ("index", "paren"):
                root = root.base if root.kind == "index" else root.operand
            if root.kind == "ident":
                var = self.lookup(root.name)
                if var is not None:
                    if var.ctype.const:
                        self.refuse("PARSE_ERROR", f"'{root.name}' est const : modification impossible.", node)
                    var.written = True
                    if var.kind == "global":
                        self.globals[root.name].written = True
                        self.effect_seen()
                    if var.kind == "param":
                        self.mark_param(root.name)
        element = ctype.element
        expr = IRExpression(_id("expr"), "index", value_type=ir_type(element), operands=(base, index), location=self.location(node))
        return expr, element

    def effect_seen(self) -> None:
        """The current function prints, exits, writes a global or an array it receives."""
        if self.current is not None:
            self.shared.mark_impure(self.path, self.current.name)

    def mark_param(self, name: str) -> None:
        assert self.current is not None
        self.effect_seen()
        for number, (param, _) in enumerate(self.current.params):
            if param == name:
                self.shared.mark(self.path, self.current.name, number, len(self.current.params))

    # -- calls ---------------------------------------------------------------------------------------
    def call(self, node: N, statement: bool) -> tuple[IRExpression, CType]:
        if node.callee.kind != "ident":
            return self.refuse("FUNCTION_POINTER_UNSUPPORTED", "Seuls les appels directs de fonctions sont pris en charge.", node)
        name = node.callee.name
        loc = self.location(node)
        if self.lookup(name) is not None:
            return self.refuse("PARSE_ERROR", f"'{name}' n'est pas une fonction.", node)
        if name in self.functions:
            return self.user_call(name, node, statement)
        if name in ("printf", "puts", "putchar"):
            self.require("stdio.h", name, node)
            if not statement:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"La valeur retournée par {name} n'est pas prise en charge.", node)
            self.effect_seen()
            return self.print_call(name, node), VOID
        if name in _MATH1 or name in _MATH2:
            self.require("math.h", name, node)
            expected = 1 if name in _MATH1 else 2
            if len(node.args) != expected:
                self.refuse("PARSE_ERROR", f"{name} attend {expected} argument(s).", node)
            args = [self.converted(a, F64, f"argument de {name}") for a in node.args]
            self.order_warning(args, node)
            return _call(_member("math", name, None, loc), args, F64, loc), F64
        if name in _ABS:
            self.require("stdlib.h", name, node)
            if len(node.args) != 1:
                self.refuse("PARSE_ERROR", f"{name} attend 1 argument.", node)
            ctype = _ABS[name]
            return _call(_member("math", "abs", None, loc), [self.converted(node.args[0], ctype, f"argument de {name}")], ctype, loc), ctype
        if name == "exit":
            self.require("stdlib.h", name, node)
            if len(node.args) != 1:
                self.refuse("PARSE_ERROR", "exit attend 1 argument.", node)
            self.effect_seen()
            return _call(_member("process", "exit", None, loc), [self.converted(node.args[0], I32, "argument de exit")], VOID, loc), VOID
        known = {"malloc", "calloc", "realloc", "free", "strlen", "strcpy", "strcmp", "scanf", "fopen", "rand", "srand", "time", "memcpy", "memset"}
        if name in known:
            return self.refuse("LIBRARY_UNSUPPORTED", f"La fonction de bibliothèque '{name}' n'est pas prise en charge.", node)
        return self.refuse("UNDEFINED_SYMBOL", f"La fonction '{name}' n'est pas déclarée (déclaration implicite refusée).", node)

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
                if signature.prototyped and [t for _, t in found.params] != [t for _, t in signature.params] or found.ret != signature.ret:
                    self.refuse("PARSE_ERROR", f"La déclaration de '{name}' ne correspond pas à sa définition dans {found.module}.", node)
                self.imports.setdefault(found.module, set()).add(name)
        if not definition.prototyped and not definition.defined:
            self.refuse("UNSUPPORTED_CONSTRUCT", f"'{name}' est déclarée sans prototype : ses arguments ne sont pas vérifiés.", node)
        if len(node.args) != len(definition.params):
            self.refuse("PARSE_ERROR", f"'{name}' attend {len(definition.params)} argument(s), {len(node.args)} donné(s).", node)
        owner = definition.module or self.path
        writes = self.shared.writes(owner, name)
        if (owner, name) in self.shared.impure:
            self.effect_seen()
        args = []
        for number, (arg, (param, ptype)) in enumerate(zip(node.args, definition.params, strict=True)):
            if ptype.is_array:
                args.append(self.borrow(arg, ptype, number < len(writes) and writes[number], f"argument '{param}' de {name}"))
            else:
                args.append(self.converted(arg, ptype, f"argument '{param}' de {name}"))
        self.order_warning(args, node)
        if definition.ret.name == "void" and not statement:
            self.refuse("PARSE_ERROR", f"La fonction void '{name}' n'a pas de valeur.", node)
        callee = IRExpression(_id("expr"), "identifier", raw=name, location=loc)
        return _call(callee, args, definition.ret, loc), definition.ret

    def borrow(self, node: N, ptype: CType, mutable: bool, what: str) -> IRExpression:
        value, ctype = self.value(node, write=mutable)
        if not ctype.is_array:
            self.refuse("PARSE_ERROR", f"Tableau attendu ({what}).", node)
        assert ctype.element is not None and ptype.element is not None
        if ctype.element.plain() != ptype.element.plain():
            self.refuse("PARSE_ERROR", f"Tableau de {ctype.element.describe()} passé là où {ptype.element.describe()} est attendu ({what}).", node)
        if mutable and ctype.const:
            self.refuse("PARSE_ERROR", f"Tableau const passé à une fonction qui le modifie ({what}).", node)
        root = node
        while root.kind in ("index", "paren"):
            root = root.base if root.kind == "index" else root.operand
        if root.kind != "ident":
            self.refuse("UNSUPPORTED_CONSTRUCT", f"Seul un tableau nommé peut être passé ({what}).", node)
        var = self.lookup(root.name)
        if mutable and var is not None:
            var.written = True
            if var.kind == "global":
                self.globals[root.name].written = True
            if var.kind == "param":
                self.mark_param(root.name)
        return IRExpression(_id("expr"), "unary", operator="&mut" if mutable else "&", value_type=ir_type(ctype.plain(), mutable),
                            operands=(value,), location=self.location(node))

    def print_call(self, name: str, node: N) -> IRExpression:
        loc = self.location(node)
        pieces: list[IRExpression] = []
        if name == "putchar":
            if len(node.args) != 1:
                self.refuse("PARSE_ERROR", "putchar attend 1 argument.", node)
            value = self.converted(node.args[0], I32, "argument de putchar")
            pieces.append(_format(self.convert(value, U8, node), "", "c", loc))
            return _call(_member("io", "print", None, loc), pieces, VOID, loc)
        if not node.args or node.args[0].kind != "string":
            self.refuse("FORMAT_UNSUPPORTED", f"Le premier argument de {name} doit être une chaîne littérale.", node)
        try:
            text = "".join(unescape(part) for part in node.args[0].parts)
        except ValueError as exc:
            return self.refuse("PARSE_ERROR", f"Chaîne invalide : {exc}.", node.args[0])
        if any(0x80 <= ord(c) <= 0xFF for c in text) and any("\\" in p for p in node.args[0].parts) and _escaped_high_byte(node.args[0].parts):
            self.refuse("STRING_UNSUPPORTED", "Octets non ASCII écrits avec \\x ou en octal : non pris en charge (écrivez le texte en UTF-8).", node.args[0])
        if "\0" in text:
            self.refuse("STRING_UNSUPPORTED", "Caractère nul dans une chaîne : non pris en charge.", node.args[0])
        if name == "puts":
            if len(node.args) != 1:
                self.refuse("PARSE_ERROR", "puts attend 1 argument.", node)
            return _call(_member("io", "print", None, loc), [_string(text + "\n")], VOID, loc)
        args = node.args[1:]
        position = 0
        literal = ""
        used = 0
        while position < len(text):
            char = text[position]
            if char != "%":
                literal += char
                position += 1
                continue
            match = _FLAGS.match(text, position)
            assert match
            flags, width, precision, length, conversion = match.groups()
            position = match.end()
            if conversion == "%" and not (flags or width or precision or length):
                literal += "%"
                continue
            if conversion is None or conversion not in "diuxXocsf":
                self.refuse("FORMAT_UNSUPPORTED", f"Format printf non pris en charge : {match.group(0)!r} "
                            "(pris en charge : %d %i %u %x %X %o %c %s %f, largeur, précision, drapeaux - + 0).", node.args[0])
            if " " in flags or "#" in flags:
                self.refuse("FORMAT_UNSUPPORTED", f"Drapeau printf non pris en charge dans {match.group(0)!r}.", node.args[0])
            if precision is not None and conversion not in "fs":
                self.refuse("FORMAT_UNSUPPORTED", f"Précision non prise en charge pour %{conversion}.", node.args[0])
            if used >= len(args):
                self.refuse("FORMAT_MISMATCH", f"{match.group(0)!r} n'a pas d'argument.", node)
            arg = args[used]
            used += 1
            if literal:
                pieces.append(_string(literal))
                literal = ""
            pieces.append(self.format_piece(arg, flags, width, precision, length or "", conversion, match.group(0)))
        if used != len(args):
            self.refuse("FORMAT_MISMATCH", f"{len(args) - used} argument(s) de printf sans format.", node)
        if literal:
            pieces.append(_string(literal))
        self.order_warning(pieces, node)
        return _call(_member("io", "print", None, loc), pieces, VOID, loc)

    def format_piece(self, arg: N, flags: str, width: str | None, precision: str | None, length: str, conversion: str, spec: str) -> IRExpression:
        loc = self.location(arg)
        align = "<" if "-" in flags else ""
        sign = "+" if "+" in flags and conversion in "dif" else ""
        zero = "0" if "0" in flags and "-" not in flags and conversion in "diuxXof" else ""
        if conversion == "s":
            if arg.kind != "string":
                self.refuse("FORMAT_UNSUPPORTED", "%s n'accepte qu'une chaîne littérale (les chaînes variables ne sont pas prises en charge).", arg)
            text = "".join(unescape(part) for part in arg.parts)
            shown = f"{align or '>'}{width or ''}{'.' + (precision or '0') if precision is not None else ''}"
            return _format(_string(text), shown, "s", loc)
        value, ctype = self.value(arg)
        if conversion == "f":
            if not ctype.is_float:
                self.refuse("FORMAT_MISMATCH", f"{spec} attend un double, reçoit {ctype.describe()}.", arg)
            value = self.convert(value, F64, arg)
            digits = "6" if precision is None else precision or "0"
            return _format(value, f"{align}{sign}{zero}{width or ''}.{digits}", "f", loc)
        if not ctype.is_integer and ctype.name != "bool":
            self.refuse("FORMAT_MISMATCH", f"{spec} attend un entier, reçoit {ctype.describe()}.", arg)
        wide = length in ("l", "ll", "z", "j", "t")
        if length == "L":
            self.refuse("FORMAT_UNSUPPORTED", f"Modificateur de longueur non pris en charge dans {spec}.", arg)
        promoted = promote(ctype)
        if wide != (BITS.get(promoted.name, 0) == 64):
            self.refuse("FORMAT_MISMATCH", f"{spec} ne correspond pas au type {ctype.describe()} de l'argument.", arg,
                        "En C, %d attend un int, %ld un long, %zu un size_t.")
        value = self.convert(value, promoted, arg)
        if conversion == "c":
            return _format(self.convert(value, U8, arg), f"{align or '>'}{width or ''}" if width else "", "c", loc)
        if conversion in "di":
            ctype = scalar("i64" if wide else "i32")
            kind = ""
        else:
            ctype = scalar("u64" if wide else "u32")
            kind = "" if conversion == "u" else conversion
        value = self.convert(value, ctype, arg)
        return _format(value, f"{align}{sign}{zero}{width or ''}{kind}", conversion, loc)

    # -- warnings ---------------------------------------------------------------------------------------
    def order_warning(self, parts: list[IRExpression], at: N, condition: IRExpression | None = None) -> None:
        """C leaves the order of evaluation of operands and arguments unspecified; Rust goes left to right."""
        if condition is not None:
            return  # ?: evaluates one branch only, after its condition
        effects = [p for p in parts if _has_effect(p, self)]
        if len(effects) >= 2:
            self.report("EVALUATION_ORDER", "L'ordre d'évaluation de ces opérandes n'est pas fixé en C (gcc peut commencer par la droite) ; "
                        "Rust évalue de gauche à droite : les effets (affichage, variables globales) peuvent changer d'ordre.",
                        at, DiagnosticSeverity.WARNING, "Rangez chaque appel dans une variable avant de les combiner.")


# -- helpers ---------------------------------------------------------------------------------------------
def _at(directive: Directive) -> N:
    return _line_node(directive.line)


def _line_node(line: int) -> N:
    return N("line", Token("op", "", line, 1))


def _relocate(node: N, line: int) -> N:
    """Macro bodies are tokenized alone: their positions are moved to the #define line."""
    for value in list(node.__dict__.values()):
        if isinstance(value, N):
            _relocate(value, line)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, N):
                    _relocate(item, line)
    node.line, node.col = line, 1
    return node


def _include_name(directive: Directive) -> tuple[str | None, bool]:
    match = re.fullmatch(r'\s*(?:<([^>]+)>|"([^"]+)")\s*', directive.rest)
    if not match:
        return None, False
    return (match.group(1), True) if match.group(1) else (match.group(2), False)


def _relative(importer: str, module: str) -> str:
    return posixpath.relpath(module, posixpath.dirname(importer) or ".")


def _doc_comment(comments: list[tuple[int, str]], line: int) -> str | None:
    found = [text for at, text in comments if at in (line - 1, line - 2) and text]
    return found[-1] if found else None


def _bytes(ctype: CType) -> int:
    if ctype.is_array:
        assert ctype.element is not None
        if ctype.size is None:
            return 8
        return ctype.size * _bytes(ctype.element)
    return {"bool": 1, "f32": 4, "f64": 8}.get(ctype.name, BITS.get(ctype.name, 8) // 8)


def _int(value: int, ctype: CType, loc: SourceLocation | None = None) -> IRExpression:
    return IRExpression(_id("expr"), "literal", raw=str(value), value_type=ir_type(ctype.plain()), literal_type="int", location=loc)


def _float(raw: str, ctype: CType, loc: SourceLocation | None = None) -> IRExpression:
    if ctype.name == "f32":
        return _cast(_float(raw, F64, loc), ctype)
    return IRExpression(_id("expr"), "literal", raw=raw, value_type=ir_type(F64), literal_type="float", location=loc)


def _bool(value: bool) -> IRExpression:
    return IRExpression(_id("expr"), "literal", raw="true" if value else "false", value_type=ir_type(BOOL), literal_type="bool")


def _string(text: str) -> IRExpression:
    return IRExpression(_id("expr"), "literal", raw=text, literal_type="string", value_type=None)


def _format(value: IRExpression, spec: str, conversion: str, loc: SourceLocation | None) -> IRExpression:
    return IRExpression(_id("expr"), "call", raw=spec, operator=conversion, callee="format", operands=(
        IRExpression(_id("expr"), "identifier", raw="format"), value), location=loc)


def _cast(value: IRExpression, ctype: CType) -> IRExpression:
    return IRExpression(_id("expr"), "unary", operator="as", value_type=ir_type(ctype.plain()), operands=(value,), location=value.location)


def _binary(op: str, left: IRExpression, right: IRExpression, ctype: CType, loc: SourceLocation | None = None) -> IRExpression:
    return IRExpression(_id("expr"), "binary", operator=op, value_type=ir_type(ctype), operands=(left, right), location=loc or left.location)


def _member(base: str, name: str, ctype: CType | None, loc: SourceLocation | None) -> IRExpression:
    root = IRExpression(_id("expr"), "identifier", raw=base, location=loc)
    return IRExpression(_id("expr"), "member", raw=name, value_type=ir_type(ctype) if ctype else None, operands=(root,), location=loc)


def _call(callee: IRExpression, args: list[IRExpression], ctype: CType, loc: SourceLocation | None) -> IRExpression:
    name = callee.raw if callee.kind == "identifier" else f"{callee.operands[0].raw}.{callee.raw}"
    return IRExpression(_id("expr"), "call", callee=name, value_type=ir_type(ctype), operands=(callee, *args), location=loc)


def _ident(name: str, ctype: CType, at: N, owner: Lowerer) -> IRExpression:
    return IRExpression(_id("expr"), "identifier", raw=name, value_type=ir_type(ctype.plain()), location=owner.location(at))


def _read(target: IRExpression, ctype: CType) -> IRExpression:
    """A copy of `target` with new identifiers: the same place, read."""
    return replace(target, id=_id("expr"), operands=tuple(_read(o, ctype) for o in target.operands))


def _block(statements: tuple[IRStatement, ...], loc: SourceLocation | None) -> IRStatement:
    test = IRExpression(_id("block"), "literal", raw="true", value_type=ir_type(BOOL), literal_type="bool")
    return IRStatement(_id("stmt"), "condition", condition_stmt=IRCondition(_id("block"), test, statements, (), loc), location=loc)


def _is_block(condition: IRCondition) -> bool:
    return condition.id.startswith("block_") and not condition.alternate


def _callee(expr: IRExpression) -> str | None:
    return expr.callee if expr.kind == "call" else None


def _constant(expr: IRExpression, values: dict[str, int | float | bool] | None = None) -> int | float | bool | None:
    """Value of a constant expression of literals and known constants (C integer constant expressions)."""
    if expr.kind == "identifier":
        return (values or {}).get(expr.raw)
    if expr.kind == "literal":
        if expr.literal_type == "int":
            return int(expr.raw)
        if expr.literal_type == "char":
            return ord(expr.raw)
        if expr.literal_type == "float":
            return float(expr.raw)
        if expr.literal_type == "bool":
            return expr.raw == "true"
        return None
    ctype = from_ir(expr.value_type)
    if expr.kind == "unary" and expr.operands:
        inner = _constant(expr.operands[0], values)
        if inner is None or ctype is None:
            return None
        if expr.operator == "as":
            if ctype.is_integer and isinstance(inner, (int, float)) and not isinstance(inner, bool):
                return _wrap(int(inner), ctype)
            if ctype.is_float:
                return float(inner)
            return None
        if expr.operator == "-" and not isinstance(inner, bool):
            return _wrap(-inner, ctype) if isinstance(inner, int) and ctype.is_integer else -inner
        if expr.operator == "~" and isinstance(inner, int) and ctype.is_integer:
            return _wrap(~inner, ctype)
        if expr.operator == "!" and isinstance(inner, bool):
            return not inner
        return None
    if expr.kind == "binary" and len(expr.operands) == 2 and ctype is not None:
        a, b = (_constant(o, values) for o in expr.operands)
        if a is None or b is None or isinstance(a, bool) or isinstance(b, bool):
            return None
        op = expr.operator
        try:
            if ctype.is_integer and isinstance(a, int) and isinstance(b, int):
                results = {"+": a + b, "-": a - b, "*": a * b, "&": a & b, "|": a | b, "^": a ^ b}
                if op in results:
                    value = results[op]
                elif op in ("/", "%") and b != 0:
                    quotient = abs(a) // abs(b) * (1 if (a >= 0) == (b >= 0) else -1)
                    value = quotient if op == "/" else a - quotient * b
                elif op == "<<" and 0 <= b < 64:
                    value = a << b
                elif op == ">>" and 0 <= b < 64:
                    value = a >> b
                else:
                    return None
                return value if fits(value, ctype) else None  # overflow: left to the compilers
            if ctype.name == "bool":
                comparisons = {"==": a == b, "!=": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}
                return comparisons.get(op or "")
        except (OverflowError, ValueError):
            return None
    return None


def _wrap(value: int, ctype: CType) -> int:
    bits = BITS[ctype.name]
    value &= (1 << bits) - 1
    if not ctype.is_unsigned and value >= 1 << (bits - 1):
        value -= 1 << bits
    return value


def _is_zero(expr: IRExpression) -> bool:
    if expr.kind == "array":
        return expr.operator == "fill" and _is_zero(expr.operands[0])
    constant = _constant(expr)
    return constant is not None and not isinstance(constant, bool) and constant == 0 and not (isinstance(constant, float) and math.copysign(1, constant) < 0)


def _has_call(expr: IRExpression) -> bool:
    if expr.kind == "call" and expr.callee not in ("format",) and not (expr.callee or "").endswith(".len"):
        return True
    return any(_has_call(o) for o in expr.operands)


def _has_effect(expr: IRExpression, owner: Lowerer) -> bool:
    """An operand whose evaluation can be observed: a call of a function that is not pure."""
    if expr.kind == "call":
        callee = expr.callee or ""
        if callee.startswith(("io.", "process.")):
            return True
        if callee in owner.functions:
            return (owner.owner(callee), callee) in owner.shared.impure
    return any(_has_effect(o, owner) for o in expr.operands)


def _breaks(body: tuple[IRStatement, ...]) -> bool:
    """A `break` that leaves this loop (not one of a nested loop)."""
    for stmt in body:
        if stmt.kind == "break":
            return True
        if stmt.kind == "condition" and stmt.condition_stmt is not None:
            if _breaks(stmt.condition_stmt.consequent) or _breaks(stmt.condition_stmt.alternate):
                return True
    return False


def _contains_switch_break(node: N) -> bool:
    """A break inside a case that is not the last statement, outside of nested loops."""
    if node.kind == "break":
        return True
    if node.kind in ("while", "do", "for", "switch"):
        return False
    for value in node.__dict__.values():
        if isinstance(value, N) and _contains_switch_break(value):
            return True
        if isinstance(value, list) and any(isinstance(v, N) and _contains_switch_break(v) for v in value):
            return True
    return False


def _escaped_high_byte(parts: list[str]) -> bool:
    return any(re.search(r"\\(x[89a-fA-F][0-9a-fA-F]|[2-3][0-7]{2})", part) for part in parts)
