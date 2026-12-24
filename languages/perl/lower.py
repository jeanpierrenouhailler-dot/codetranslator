"""Perl tree -> IR, with Perl's semantics made explicit.

The IR keeps Perl's operations: an operation of the language is a call whose callee is an
`identifier` with the operator "pl" (raw: the operation), mapped by the Python generator to the
helpers of languages/python/plrt.py. What the lowering settles:
- context: each expression is lowered in scalar or list context (an array in scalar context is its
  length, a list in a list is flattened: `spread`);
- names: `my` variables get Python names, unique in their Python function (a `my` in an inner block that
  hides another is renamed; `$x` and `@x` are two variables);
- subs: their parameters (from `my (...) = @_;`, `shift`, or a signature), whether they return a list or a
  scalar, and the value of their last statement (implicit return);
- the captures ($1…) of each block, which Perl restores when the block ends;
- where an operation dies (file and line), for Perl's error messages.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import NoReturn

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.ir.schema import (
    CURRENT_IR_VERSION,
    IRCondition,
    IRConstant,
    IRException,
    IRExpression,
    IRFunction,
    IRImport,
    IRImportBinding,
    IRLoop,
    IRModule,
    IRParameter,
    IRReturn,
    IRStatement,
    IRType,
    IRVariable,
    ProvenanceMetadata,
    generate_stable_id,
)

from .names import free_name, module_alias, python_function_name
from .parser import N, version_tuple
from .regex import RegexRefused, convert

PARSER_LABEL = "perl-recursive-descent (sous-ensemble Perl 5.40)"
ADAPTER_VERSION = "0.1.0"

_SCALAR = IRType(id="t_scalar", name="scalar", kind="unknown")
_NUMERIC_OPS = {"+": "add", "-": "sub", "*": "mul", "**": "pow"}
_COMPARE = {"==": "num_eq", "!=": "num_ne", "<": "lt", "<=": "le", ">": "gt", ">=": "ge", "<=>": "ncmp",
            "eq": "str_eq", "ne": "str_ne", "lt": "str_lt", "le": "str_le", "gt": "str_gt", "ge": "str_ge", "cmp": "scmp"}
_LIST_UTIL = {"sum", "sum0", "max", "min", "maxstr", "minstr", "first", "any", "all", "none", "reduce", "uniq", "uniqnum", "product"}
_POSIX = {"floor", "ceil", "fmod"}
_PRAGMAS = {"strict", "warnings", "utf8", "feature", "lib", "constant", "Exporter", "List::Util", "POSIX", "parent", "base", "integer"}
# Built-in functions whose value is a list.
_LIST_BUILTINS = {"sort", "map", "grep", "split", "reverse", "splice", "uniq", "uniqnum", "keys", "values"}
_REFUSED_FUNCTIONS = {
    "rand": ("UNSUPPORTED_CONSTRUCT", "rand n'est pas pris en charge : les suites aléatoires diffèrent d'un langage à l'autre."),
    "srand": ("UNSUPPORTED_CONSTRUCT", "srand n'est pas pris en charge."),
    "time": ("UNSUPPORTED_CONSTRUCT", "time n'est pas pris en charge."), "localtime": ("UNSUPPORTED_CONSTRUCT", "localtime n'est pas pris en charge."),
    "gmtime": ("UNSUPPORTED_CONSTRUCT", "gmtime n'est pas pris en charge."), "sleep": ("UNSUPPORTED_CONSTRUCT", "sleep n'est pas pris en charge."),
    "open": ("UNSUPPORTED_CONSTRUCT", "Les fichiers (open) ne sont pas pris en charge."), "close": ("UNSUPPORTED_CONSTRUCT", "close n'est pas pris en charge."),
    "binmode": ("UNSUPPORTED_CONSTRUCT", "binmode n'est pas pris en charge."), "system": ("UNSUPPORTED_CONSTRUCT", "system n'est pas pris en charge."),
    "exec": ("UNSUPPORTED_CONSTRUCT", "exec n'est pas pris en charge."), "unlink": ("UNSUPPORTED_CONSTRUCT", "unlink n'est pas pris en charge."),
    "keys": ("HASH_UNSUPPORTED", "keys (hachages) n'est pas pris en charge."), "values": ("HASH_UNSUPPORTED", "values (hachages) n'est pas pris en charge."),
    "each": ("HASH_UNSUPPORTED", "each (hachages) n'est pas pris en charge."), "exists": ("HASH_UNSUPPORTED", "exists n'est pas pris en charge."),
    "delete": ("HASH_UNSUPPORTED", "delete n'est pas pris en charge."), "ref": ("REFERENCE_UNSUPPORTED", "ref (références) n'est pas pris en charge."),
    "pack": ("UNSUPPORTED_CONSTRUCT", "pack n'est pas pris en charge."), "unpack": ("UNSUPPORTED_CONSTRUCT", "unpack n'est pas pris en charge."),
    "caller": ("UNSUPPORTED_CONSTRUCT", "caller n'est pris en charge que dans « main() unless caller; »."),
    "shuffle": ("UNSUPPORTED_CONSTRUCT", "shuffle n'est pas pris en charge : les suites aléatoires diffèrent."),
    "fc": ("UNSUPPORTED_CONSTRUCT", "fc n'est pas pris en charge : utilisez lc."), "kill": ("UNSUPPORTED_CONSTRUCT", "kill n'est pas pris en charge."),
    "lock": ("UNSUPPORTED_CONSTRUCT", "lock n'est pas pris en charge."), "umask": ("UNSUPPORTED_CONSTRUCT", "umask n'est pas pris en charge."),
    "chdir": ("UNSUPPORTED_CONSTRUCT", "chdir n'est pas pris en charge."), "rmdir": ("UNSUPPORTED_CONSTRUCT", "rmdir n'est pas pris en charge."),
    "readline": ("UNSUPPORTED_CONSTRUCT", "readline n'est pas pris en charge."), "local": ("LOCAL_UNSUPPORTED", "local n'est pas pris en charge."),
    "chop": ("UNSUPPORTED_CONSTRUCT", "chop n'est pas pris en charge : utilisez substr."),
}


class Refused(Exception):
    def __init__(self, code: str, message: str, line: int, col: int, hint: str | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col, self.hint = code, message, line, col, hint


@dataclass
class Param:
    name: str
    sigil: str  # $ or @ (slurpy)
    default: N | None = None


@dataclass
class SubInfo:
    """A sub of a module: what its callers need to know."""

    name: str
    python: str
    path: str
    params: list[Param]
    signature: bool
    is_list: bool = False
    line: int = 0
    rest: bool = False  # accepts extra arguments (*_pl_rest)
    maybe_empty: bool = False  # `return;` or an empty body: the empty list in list context, undef in scalar context


@dataclass
class ModuleInfo:
    """A module of the project (.pm): its package, its subs, what it exports."""

    path: str
    package: str
    subs: dict[str, SubInfo]
    export: list[str]
    export_ok: list[str]
    constants: set[str]


@dataclass
class Scope:
    parent: Scope | None
    kind: str  # file | sub | block
    names: dict[tuple[str, str], str] = field(default_factory=dict)
    caps: str | None = None
    needs_caps_init: bool = False
    types: dict[str, str] = field(default_factory=dict)  # Python name -> type proven for the whole scope (a counter of 1..10)

    def lookup(self, key: tuple[str, str]) -> tuple[str, Scope] | None:
        scope: Scope | None = self
        while scope is not None:
            if key in scope.names:
                return scope.names[key], scope
            scope = scope.parent
        return None


@dataclass
class Fn:
    """A Python scope being written: a function, or the module's top level."""

    taken: set[str]
    is_module: bool
    sub: SubInfo | None = None
    assigned_globals: set[str] = field(default_factory=set)
    err: str | None = None
    loops: list[str] = field(default_factory=list)  # "loop", "block" or "eval" for each enclosing statement that last/next see
    values: list[str | None] = field(default_factory=list)  # for each of them: the variable of the loop's value (last statement)
    pending_value: str | None = None  # the next loop lowered is the last statement of its sub: its value goes there
    sort_vars: dict[str, str] = field(default_factory=dict)
    in_eval: int = 0


def _t(name: str) -> IRType:
    return IRType(id=f"t_{name}", name=name, kind="primitive" if name in ("str", "num", "int", "bool") else "unknown")


def _type(e: IRExpression) -> str:
    return e.value_type.name if e.value_type else "any"


class Lowerer:
    def __init__(self, path: str, tree: list[N], comments: list[tuple[int, str]], modules: dict[str, ModuleInfo],
                 resolve: Callable[[str, list[str]], str | None]) -> None:
        self.path = path
        self.tree = tree
        self.comments = comments
        self.modules = modules  # other modules of the project, by path
        self.resolve = resolve
        self.ids = itertools.count(1)
        self.diagnostics: list[Diagnostic] = []
        self.package = "main"
        self.say = False
        self.lib: list[str] = []
        self.default_lib: list[str] = []  # the folders of `use lib` of the other files (@INC is shared)
        self.subs: dict[str, SubInfo] = {}
        self.imported: dict[str, tuple[str, SubInfo | None, str]] = {}  # perl name -> (module path, sub, kind fn|const)
        self.packages: dict[str, str] = {}  # package used -> module path
        self.list_util: set[str] = set()
        self.posix: set[str] = set()
        self.constants: dict[str, str] = {}
        self.module_taken: set[str] = set()
        self.hoisted: dict[str, str] = {}  # python name of a file lexical read by a sub -> sigil
        self.export: list[str] = []
        self.export_ok: list[str] = []
        self.calls: dict[str, list[tuple[int, bool]]] = {}  # sub -> (argument count, spread) of each call
        self.fn = Fn(set(), True)
        self.file_scope = Scope(None, "file")
        self.scope = self.file_scope
        self.export_nodes: set[int] = set()
        self.print_direct: set[int] = set()
        self.utf8 = False  # calls that are arguments of print or say
        self.use_nodes: dict[str, N] = {}
        self.qualified_used: set[str] = set()

    # -- helpers ---------------------------------------------------------------------------------
    def refuse(self, code: str, message: str, at: N | None, hint: str | None = None) -> NoReturn:
        raise Refused(code, message, at.line if at else 1, at.col if at else 1, hint)

    def uid(self, prefix: str) -> str:
        return generate_stable_id(prefix, self.path, str(next(self.ids)))

    def loc(self, node: N | None) -> SourceLocation | None:
        if node is None:
            return None
        start = SourcePosition(max(1, node.line), max(1, node.col))
        return SourceLocation(self.path, start, SourcePosition(start.line, start.column + 1), "perl")

    def warn(self, code: str, message: str, at: N | None) -> None:
        self.diagnostics.append(Diagnostic(code, message, DiagnosticSeverity.WARNING, "perl", self.loc(at)))

    def stmt(self, kind: str, at: N | None, **fields: object) -> IRStatement:
        return IRStatement(id=self.uid("stmt"), kind=kind, location=self.loc(at), **fields)  # type: ignore[arg-type]

    def e(self, kind: str, at: N | None, raw: str = "", typ: str = "any", **fields: object) -> IRExpression:
        return IRExpression(id=self.uid("expr"), kind=kind, raw=raw, value_type=_t(typ), location=self.loc(at), **fields)  # type: ignore[arg-type]

    def lit(self, at: N | None, value: object) -> IRExpression:
        if value is None:
            return self.e("literal", at, "null", "undef", literal_type="null")
        if isinstance(value, bool):
            return self.e("literal", at, "true" if value else "false", "bool", literal_type="bool")
        if isinstance(value, int):
            return self.e("literal", at, str(value), "int", literal_type="int")
        if isinstance(value, float):
            return self.e("literal", at, repr(value), "num", literal_type="float")
        return self.e("literal", at, str(value), "str", literal_type="string")

    def pl(self, op: str, at: N | None, *args: IRExpression, typ: str = "any") -> IRExpression:
        callee = self.e("identifier", at, op, operator="pl")
        return self.e("call", at, op, typ, operands=(callee, *args), operator="pl")

    def ident(self, name: str, at: N | None, typ: str = "any", operator: str | None = None) -> IRExpression:
        return self.e("identifier", at, name, typ, operator=operator)

    def where(self, at: N) -> tuple[IRExpression, IRExpression]:
        return self.ident("_PL_FILE", at, "str", operator="plfile"), self.lit(at, at.line)

    def new_name(self, perl: str, sigil: str) -> str:
        base = perl if perl != "_" else "it"
        if sigil == "@" and (("$", perl) in self.scope.names or base in self.fn.taken):
            base = f"{base}_list" if perl != "_" else "items"
        name = free_name(base, self.fn.taken | self.module_taken)
        self.fn.taken.add(name)
        return name

    def declare(self, var: N, sigil: str | None = None) -> str:
        sigil = sigil or var.sigil
        if var.name in ("a", "b") and sigil == "$":
            self.refuse("SORT_VARIABLE", "my $a ou my $b masque les variables de sort : choisissez un autre nom.", var)
        if var.name == "_" or var.name.isdigit():
            self.refuse("UNSUPPORTED_CONSTRUCT", f"my {sigil}{var.name} n'est pas pris en charge.", var)
        name = self.new_name(var.name, sigil)
        self.scope.names[(sigil, var.name)] = name
        return name

    def variable(self, var: N, sigil: str, write: bool = False) -> IRExpression:
        """A use of a declared variable (sigil: $ or @)."""
        if sigil == "$" and var.name in self.fn.sort_vars:
            return self.ident(self.fn.sort_vars[var.name], var)
        found = self.scope.lookup((sigil, var.name))
        if found is None:
            shown = f"{sigil}{var.name}"
            if var.name in ("a", "b") and sigil == "$":
                self.refuse("SORT_VARIABLE", f"{shown} n'existe que dans un bloc de sort ou de reduce.", var)
            self.refuse("UNDEFINED_VARIABLE", f"Variable non déclarée : {shown} (déclarez-la avec my).", var,
                        "Le sous-ensemble suit use strict : chaque variable est déclarée par my.")
        name, owner = found
        is_global = not self.fn.is_module and owner.kind == "file"
        if name in owner.types:
            return self.ident(name, var, owner.types[name])
        if is_global:
            self.hoisted[name] = sigil
            if write:
                self.fn.assigned_globals.add(name)
        return self.ident(name, var, "list" if sigil == "@" else "any", operator="global" if is_global else None)

    # -- module ------------------------------------------------------------------------------------
    def lower(self) -> IRModule:
        self.prepare()
        statements: list[IRStatement] = []
        entry: list[IRStatement] = []
        functions: list[IRFunction] = []
        constants: list[IRConstant] = []
        imports: list[IRImport] = []
        for node in self.tree:
            if node.kind == "sub":
                functions.append(self.sub(node))
            elif node.kind in ("use", "package", "forward"):
                if node.kind == "use" and node.module == "constant" and not node.no:
                    constants.extend(self.constant(node))
            elif self.is_entry_guard(node):
                entry.extend(self.statement(node.clauses[0][1][0]))
            elif id(node) in self.export_nodes:
                continue
            else:
                statements.extend(self.statement(node))
        statements = self.with_caps(self.file_scope, statements)
        imports = self.module_imports()
        functions = [self.finish_function(f) for f in functions]
        variables = tuple(IRVariable(id=self.uid("var"), name=name, type_ref=_t("list" if sigil == "@" else "any"), scope="module")
                          for name, sigil in self.hoisted.items())
        return IRModule(
            id=self.uid("module"), name=self.path.rsplit("/", 1)[-1].rsplit(".", 1)[0], path=self.path,
            provenance=ProvenanceMetadata(source_language="perl", adapter_id="perl", adapter_version=ADAPTER_VERSION, parser=PARSER_LABEL,
                                          notes=(f"package {self.package}",)),
            schema_version=CURRENT_IR_VERSION, imports=tuple(imports), constants=tuple(constants), variables=variables,
            functions=tuple(functions), statements=tuple(statements), entry_statements=tuple(entry),
            comments=self.header_comments(),
            diagnostics=tuple(self.diagnostics),
        )

    def header_comments(self) -> tuple[str, ...]:
        first = min((n.line for n in self.tree), default=10**9)
        kept = [text.strip() for line, text in self.comments if line < first and not text.startswith("!")]
        while kept and not kept[0]:
            kept.pop(0)
        return tuple(kept)[:20]

    def module_imports(self) -> list[IRImport]:
        """One import per module used: the names it imports, its package for the calls Pkg::f(), or only its loading."""
        out: list[IRImport] = []
        for package, path in self.packages.items():
            names = [n for n, (p, _sub, _kind) in self.imported.items() if p == path]
            loc = self.loc(self.use_nodes.get(package))
            if names:
                bindings = tuple(IRImportBinding(n, python_function_name(n)) for n in names)
                out.append(IRImport(id=self.uid("imp"), source=path, symbols=tuple(names), is_relative=True, location=loc,
                                    import_kind="symbols", bindings=bindings))
            if package in self.qualified_used:
                out.append(IRImport(id=self.uid("imp"), source=path, alias=module_alias(package), is_relative=True, location=loc,
                                    import_kind="namespace"))
            if not names and package not in self.qualified_used:
                out.append(IRImport(id=self.uid("imp"), source=path, is_relative=True, location=loc, import_kind="side_effect"))
        return out

    def prepare(self) -> None:
        """Pragmas, package, imports, constants and the subs of the file, before any statement is lowered."""
        for node in self.tree:
            if node.kind == "use":
                self.pragma(node)
            elif node.kind == "package":
                if self.package != "main" or any(n.kind not in ("use", "package") for n in self.tree[:self.tree.index(node)]):
                    self.refuse("UNSUPPORTED_CONSTRUCT", "package doit être en tête du fichier, avant le code (un paquet par fichier).", node)
                self.package = node.name
            elif self.is_export(node):
                self.export_nodes.add(id(node))
            elif node.kind == "sub":
                if node.name in self.subs:
                    self.refuse("DUPLICATE_SUB", f"La sub {node.name} est définie deux fois.", node)
                self.subs[node.name] = self.sub_info(node)
        for name in self.subs:
            self.module_taken.add(self.subs[name].python)
        self.module_taken.update(self.constants.values())
        for perl_name, (_path, _sub, kind) in self.imported.items():
            self.module_taken.add(python_function_name(perl_name))
        self.module_taken.update({"_PL_FILE"})
        self.classify_subs()
        self.fn = Fn(set(self.module_taken), True)

    def pragma(self, node: N) -> None:
        if node.version is not None:
            version = version_tuple(node.version)
            if version >= (5, 10):
                self.say = True
            return
        module = node.module
        words = _words(node.args) if node.args is not None and node.module != "constant" else []
        if node.no:
            if module in ("warnings", "strict", "feature", "integer") and module != "integer":
                return
            self.refuse("UNSUPPORTED_CONSTRUCT", f"no {module} n'est pas pris en charge.", node)
        if module == "strict" or module == "Exporter":
            return
        if module == "warnings":
            if node.args is not None and any(w.upper() == "FATAL" for w in words):
                self.refuse("UNSUPPORTED_CONSTRUCT", "use warnings FATAL n'est pas pris en charge.", node)
            return
        if module == "utf8":
            self.utf8 = True
            return
        if module == "integer":
            self.refuse("UNSUPPORTED_CONSTRUCT", "use integer n'est pas pris en charge.", node)
        if module == "feature":
            for word in words:
                if word == "say":
                    self.say = True
                elif word not in ("signatures", "state") and not word.startswith(":5."):
                    self.refuse("UNSUPPORTED_CONSTRUCT", f"La fonctionnalité {word} n'est pas prise en charge.", node)
                elif word.startswith(":5.") and version_tuple(word[1:]) >= (5, 10):
                    self.say = True
            return
        if module == "lib":
            for word in words:
                if word.startswith("/") or ".." in word.split("/"):
                    self.refuse("UNSUPPORTED_CONSTRUCT", "use lib accepte seulement un dossier relatif du projet ('lib').", node)
                self.lib.append(word.rstrip("/") or ".")
            if not words:
                self.refuse("UNSUPPORTED_CONSTRUCT", "use lib avec un chemin calculé n'est pas pris en charge : écrivez use lib 'lib';.", node)
            return
        if module in ("parent", "base"):
            if words == ["Exporter"] or words == ["-norequire", "Exporter"]:
                return
            self.refuse("CLASS_UNSUPPORTED", "L'héritage (use parent) n'est pas pris en charge.", node)
        if module == "constant":
            for name_token, _value in node.args.pairs:
                name = name_token.value
                self.constants[name] = python_function_name(name)
            return
        if module == "List::Util":
            if node.args is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", "use List::Util sans liste n'importe rien : écrivez use List::Util qw(sum max);.", node)
            for word in words:
                if word not in _LIST_UTIL:
                    self.refuse("UNSUPPORTED_CONSTRUCT", f"List::Util::{word} n'est pas pris en charge.", node)
            self.list_util.update(words)
            return
        if module == "POSIX":
            if node.args is None or any(w not in _POSIX for w in words):
                self.refuse("UNSUPPORTED_CONSTRUCT", "Seuls floor, ceil et fmod de POSIX sont pris en charge : use POSIX qw(floor ceil);.", node)
            self.posix.update(words)
            return
        if module in ("Data::Dumper", "Scalar::Util", "Carp", "Getopt::Long", "FindBin", "File::Basename"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"Le module {module} n'est pas pris en charge.", node)
        self.use_module(node, module, words)

    def use_module(self, node: N, module: str, words: list[str]) -> None:
        path = self.resolve(module, self.lib or self.default_lib)
        if path is None:
            if module.split("::")[0][:1].isupper():
                self.refuse("IMPORT_UNRESOLVED", f"Module {module} introuvable dans le projet (use lib 'dossier'; ?).", node,
                            "Un module du projet se charge avec use lib 'lib'; puis use Module;.")
            self.refuse("UNSUPPORTED_CONSTRUCT", f"Le module {module} n'est pas pris en charge.", node)
        info = self.modules.get(path)
        if info is None:
            self.refuse("IMPORT_UNRESOLVED", f"Module {module} non analysé ({path}).", node)
        if info.package != module:
            self.refuse("IMPORT_UNRESOLVED", f"{path} déclare le paquet {info.package}, pas {module}.", node)
        self.packages[module] = path
        self.use_nodes[module] = node
        names = words if node.args is not None else list(info.export)
        for name in names:
            if name.startswith((":", "$", "@", "%")):
                self.refuse("UNSUPPORTED_CONSTRUCT", f"L'import {name} n'est pas pris en charge : importez des subs par leur nom.", node)
            if name not in info.export and name not in info.export_ok:
                self.refuse("IMPORT_UNRESOLVED", f"\"{name}\" n'est pas exporté par le module {module}.", node)
            if name in info.subs:
                self.imported[name] = (path, info.subs[name], "fn")
            elif name in info.constants:
                self.imported[name] = (path, None, "const")
            else:
                self.refuse("IMPORT_UNRESOLVED", f"{module} exporte {name}, qui n'est ni une sub ni une constante du module.", node)

    def is_entry_guard(self, node: N) -> bool:
        """`main() unless caller;`: the program's entry, skipped when the file is loaded by another."""
        if node.kind != "if" or not node.negate or not node.modifier or len(node.clauses) != 1:
            return False
        cond, body = node.clauses[0]
        return cond.kind == "call" and cond.name == "caller" and not cond.args and len(body) == 1 and body[0].kind == "expr"

    def is_export(self, node: N) -> bool:
        """our @EXPORT_OK = qw(…); our @EXPORT = …; our @ISA = ('Exporter'); our $VERSION = …;"""
        if node.kind != "expr" or node.expr.kind != "assign" or node.expr.target.kind != "my" or not node.expr.target.our:
            return False
        targets = node.expr.target.vars
        if len(targets) != 1:
            return False
        name = targets[0].name
        if name in ("EXPORT", "EXPORT_OK") and targets[0].sigil == "@":
            words = _words(node.expr.value)
            if not words and node.expr.value.kind not in ("list",):
                self.refuse("UNSUPPORTED_CONSTRUCT", f"@{name} doit être une liste de noms (qw(…)).", node)
            (self.export if name == "EXPORT" else self.export_ok).extend(words)
            return True
        return name in ("ISA", "VERSION")

    def constant(self, node: N) -> list[IRConstant]:
        out = []
        for name_token, value in node.args.pairs:
            if value.kind in ("list", "words", "range"):
                self.refuse("UNSUPPORTED_CONSTRUCT", f"Une constante liste ({name_token.value}) n'est pas prise en charge.", node)
            expr = self.scalar(value)
            out.append(IRConstant(id=self.uid("const"), name=self.constants[name_token.value], value=expr, type_ref=_t(_type(expr)),
                                  exported=True, location=self.loc(node)))
        return out

    # -- subs ----------------------------------------------------------------------------------------
    def sub_info(self, node: N) -> SubInfo:
        info = self.sub_signature(node)
        info.maybe_empty = not node.body or any(s.kind == "return" and s.value is None for s in _walk_statements(node.body))
        return info

    def sub_signature(self, node: N) -> SubInfo:
        python = python_function_name(node.name)
        if node.params is not None:
            params = [Param(p.name, p.sigil, p.default) for p in node.params]
            return SubInfo(node.name, python, self.path, params, True, line=node.line)
        params, _ = self.prologue(node)
        return SubInfo(node.name, python, self.path, params, False, line=node.line)

    def prologue(self, node: N) -> tuple[list[Param], int]:
        """The parameters of a sub without signature: my (...) = @_; or my $x = shift; (several), at the start of its body."""
        params: list[Param] = []
        count = 0
        for stmt in node.body:
            if stmt.kind != "expr" or stmt.expr.kind != "assign" or stmt.expr.op != "=" or stmt.expr.target.kind != "my":
                break
            target, value = stmt.expr.target, stmt.expr.value
            if value.kind == "var" and value.sigil == "@" and value.name == "_":
                if not target.paren and target.vars[0].sigil == "$":
                    self.refuse("ARGS_UNSUPPORTED", "my $n = @_; (nombre d'arguments) n'est pas pris en charge.", stmt)
                for index, var in enumerate(target.vars):
                    if var.sigil == "@" and index != len(target.vars) - 1:
                        self.refuse("ARGS_UNSUPPORTED", "Un tableau ne peut être que le dernier paramètre.", var)
                    params.append(Param(var.name, var.sigil))
                count += 1
                break
            if not target.paren and len(target.vars) == 1 and target.vars[0].sigil == "$" and _is_shift(value):
                params.append(Param(target.vars[0].name, "$"))
                count += 1
                continue
            if not target.paren and len(target.vars) == 1 and target.vars[0].sigil == "$" and value.kind == "binop" \
                    and value.op in ("||", "//") and _is_shift(value.left):
                params.append(Param(target.vars[0].name, "$", default=value))
                count += 1
                continue
            break
        return params, count

    def classify_subs(self) -> None:
        """Which subs return a list: fixed point, since a sub that returns another's value has its kind."""
        changed = True
        while changed:
            changed = False
            for node in self.tree:
                if node.kind == "sub" and not self.subs[node.name].is_list and self.returns_list(node.body):
                    self.subs[node.name].is_list = True
                    changed = True

    def returns_list(self, body: list[N]) -> bool:
        for stmt in _walk_statements(body):
            if stmt.kind == "return" and stmt.value is not None and self.is_list_expr(stmt.value):
                return True
        last = _last_value(body)
        return last is not None and self.is_list_expr(last)

    def is_list_expr(self, node: N) -> bool:
        kind = node.kind
        if kind == "var":
            return bool(node.sigil == "@")
        if kind == "list":
            return len(node.items) != 1 or self.is_list_expr(node.items[0])
        if kind in ("range", "words"):
            return True
        if kind == "my":
            return node.paren or any(v.sigil == "@" for v in node.vars)
        if kind == "ternary":
            return self.is_list_expr(node.yes) or self.is_list_expr(node.no)
        if kind == "binop" and node.op == "x":
            return node.left.kind == "list" and getattr(node.left, "parens", False)
        if kind == "match":
            return "g" in node.flags
        if kind == "call":
            if node.name in ("sort", "map", "grep", "split", "splice", "uniq", "uniqnum"):
                return True
            if node.name == "reverse":
                return True
            info = self.sub_by_name(node.name)
            return info is not None and info.is_list
        if kind == "assign":
            return self.is_list_expr(node.target)
        return False

    def sub_by_name(self, name: str) -> SubInfo | None:
        if name in self.subs:
            return self.subs[name]
        if name in self.imported and self.imported[name][2] == "fn":
            return self.imported[name][1]
        if "::" in name:
            package, _, sub = name.rpartition("::")
            path = self.packages.get(package)
            if path is not None:
                return self.modules[path].subs.get(sub)
        return None

    def sub(self, node: N) -> IRFunction:
        info = self.subs[node.name]
        saved_fn, saved_scope = self.fn, self.scope
        # The Python names of the file's variables are taken too: a `my` of the sub must not make one of them local.
        self.fn = Fn(set(self.module_taken) | set(self.file_scope.names.values()), False, sub=info)
        self.scope = Scope(self.file_scope, "sub")
        try:
            params: list[IRParameter] = []
            body_nodes = node.body
            prelude: list[IRStatement] = []
            if info.signature:
                for p in info.params:
                    default = None
                    if p.default is not None:
                        if p.default.kind not in ("num", "str") and not (p.default.kind == "unop" and p.default.operand.kind == "num") \
                                and not (p.default.kind == "call" and p.default.name == "undef" and not p.default.args):
                            self.refuse("DEFAULT_UNSUPPORTED", "Valeur par défaut de signature : seul un littéral est pris en charge.", p.default)
                        default = self.scalar(p.default)
                    name = self.declare(N("var", node, sigil=p.sigil, name=p.name))
                    params.append(IRParameter(id=self.uid("param"), name=name, type_ref=_SCALAR, default_value=default,
                                              is_variadic=p.sigil == "@"))
            else:
                _, used = self.prologue(node)
                for p in info.params:
                    name = self.declare(N("var", node, sigil=p.sigil, name=p.name))
                    params.append(IRParameter(id=self.uid("param"), name=name, type_ref=_SCALAR,
                                              default_value=None if p.sigil == "@" else self.lit(node, None), is_variadic=p.sigil == "@"))
                    if p.sigil == "@":
                        prelude.append(self.stmt("assignment", node, target=self.ident(name, node, "list"), operator="=",
                                                 expression=self.pl("to_list", node, self.ident(name, node, "list"), typ="list")))
                    if p.default is not None:
                        value = self.scalar(N("binop", p.default, op=p.default.op, left=N("var", p.default, sigil="$", name=p.name),
                                              right=p.default.right))
                        prelude.append(self.stmt("assignment", p.default, target=self.ident(name, p.default), operator="=", expression=value))
                body_nodes = node.body[used:]
            self.check_args_use(body_nodes)
            body = prelude + self.sub_body(body_nodes, info)
            body = self.with_caps(self.scope, body)
            if self.fn.err is not None:
                body.insert(0, self.stmt("assignment", node, target=self.ident(self.fn.err, node, "str"), operator="=",
                                         expression=self.lit(node, "")))
            for name in sorted(self.fn.assigned_globals, reverse=True):  # Python: `global x` before x is assigned
                body.insert(0, self.stmt("declaration", node, variable_decl=IRVariable(id=self.uid("var"), name=name, scope="global")))
            return IRFunction(id=self.uid("fn"), name=info.python, parameters=tuple(params),
                              return_type=_t("list" if info.is_list else "scalar"), body=tuple(body), exported=True,
                              location=self.loc(node))
        finally:
            self.fn, self.scope = saved_fn, saved_scope

    def finish_function(self, fn: IRFunction) -> IRFunction:
        """Extra arguments: a sub called with more values than its parameters (or a list) gets *_pl_rest."""
        info = next(i for i in self.subs.values() if i.python == fn.name)
        if info.signature or any(p.is_variadic for p in fn.parameters):
            return fn
        calls = self.calls.get(info.name, [])
        exported = info.name in self.export or info.name in self.export_ok
        if exported or any(spread or count > len(fn.parameters) for count, spread in calls):
            rest = IRParameter(id=self.uid("param"), name="_pl_rest", type_ref=IRType(id="t_rest", name="rest", kind="unknown"),
                               is_variadic=True)
            return replace(fn, parameters=(*fn.parameters, rest))
        return fn

    def check_args_use(self, body: list[N]) -> None:
        for node in _walk_nodes(body):
            if node.kind == "var" and node.name == "_" and node.sigil == "@":
                self.refuse("ARGS_UNSUPPORTED", "@_ n'est pris en charge qu'en tête de sub : my (...) = @_; ou my $x = shift;.", node)
            if node.kind == "elem" and node.name == "_":
                self.refuse("ARGS_UNSUPPORTED", "$_[i] (alias des arguments) n'est pas pris en charge : copiez les arguments avec my (...) = @_;.", node)
            if node.kind == "call" and node.name in ("shift", "pop") and not node.args:
                self.refuse("ARGS_UNSUPPORTED", f"{node.name} sans argument (lit @_) n'est pris en charge qu'en tête de sub.", node)

    def sub_body(self, body: list[N], info: SubInfo) -> list[IRStatement]:
        out: list[IRStatement] = []
        for node in body[:-1]:
            out.extend(self.statement(node))
        if body:
            out.extend(self.tail(body[-1], info.is_list))
        else:
            out.append(self.stmt("return", None, return_stmt=IRReturn(id=self.uid("ret"),
                                                                      value=self.pl("list", None, typ="list") if info.is_list else None)))
        return out

    def ret(self, at: N | None, value: IRExpression | None) -> IRStatement:
        return self.stmt("return", at, return_stmt=IRReturn(id=self.uid("ret"), value=value, location=self.loc(at)))

    def ret_value(self, node: N | None, is_list: bool) -> IRExpression | None:
        if node is None:
            return self.pl("list", node, typ="list") if is_list else None
        if is_list:
            return self.listv(node)
        return self.scalar(node)

    def tail(self, node: N, is_list: bool) -> list[IRStatement]:
        """The last statement of a sub: its value is what the sub returns."""
        kind = node.kind
        if kind == "return":
            return self.statement(node)
        if kind == "expr":
            expr = node.expr
            if expr.kind == "eval":
                pre: list[IRStatement] = []
                value = self.eval_value(expr, pre)
                return [*pre, self.ret(node, self.wrap_list(value, is_list))]
            if expr.kind == "assign" or expr.kind == "incdec" or expr.kind == "subst":
                return self.statement_with_value(node, is_list)
            if expr.kind == "call" and expr.name in ("die",):
                return self.statement(node)
            if expr.kind == "my":
                out = self.statement(node)
                if len(expr.vars) == 1 and not expr.paren:
                    value = self.variable(expr.vars[0], expr.vars[0].sigil)
                    return [*out, self.ret(node, value if is_list or expr.vars[0].sigil == "$" else self.pl("len", node, value, typ="int"))]
                return [*out, self.ret(node, self.pl("list", node, typ="list") if is_list else self.lit(node, 0))]
            return [self.ret(node, self.ret_value(expr, is_list))]
        if kind == "if":
            return self.tail_if(node, is_list)
        if kind in ("while", "foreach", "cfor"):
            # The value of a loop: its last condition (a foreach: false), undef when it ends with last.
            temp = free_name("value", self.fn.taken | self.module_taken)
            self.fn.taken.add(temp)
            self.fn.pending_value = temp
            loop = self.statement(node)
            return [*loop, self.ret(node, self.wrap_list(self.ident(temp, node), is_list))]
        if kind == "bare":
            self.push_scope("block")
            try:
                inner: list[IRStatement] = []
                for stmt in node.body[:-1]:
                    inner.extend(self.statement(stmt))
                if node.body:
                    inner.extend(self.tail(node.body[-1], is_list))
                else:
                    inner.append(self.ret(node, self.pl("list", node, typ="list") if is_list else None))
                return self.with_caps(self.scope, inner)
            finally:
                self.pop_scope()
        if kind in ("last", "next"):
            return self.statement(node)
        return [*self.statement(node), self.ret(node, self.pl("list", node, typ="list") if is_list else None)]

    def wrap_list(self, value: IRExpression, is_list: bool) -> IRExpression:
        return self.pl("list", None, value, typ="list") if is_list and _type(value) != "list" else value

    def tail_if(self, node: N, is_list: bool) -> list[IRStatement]:
        """if … elsif … else as the last statement: when no branch runs, the sub returns the value of the last condition."""
        clauses = node.clauses
        out: list[IRStatement] = []

        def build(index: int) -> list[IRStatement]:
            cond, body = clauses[index]
            last = index == len(clauses) - 1
            needs_value = last and node.else_body is None
            pre: list[IRStatement] = []
            test = self.scalar(cond)
            if needs_value:
                temp = free_name("cond", self.fn.taken | self.module_taken)
                self.fn.taken.add(temp)
                pre.append(self.stmt("assignment", cond, target=self.ident(temp, cond, _type(test)), operator="=", expression=test))
                test = self.ident(temp, cond, _type(test))
            if node.negate:
                test = self.pl("not", cond, test, typ="bool")
            consequent = self.block_tail(body, is_list)
            if not last:
                alternate = build(index + 1)
            elif node.else_body is not None:
                alternate = self.block_tail(node.else_body, is_list)
            else:
                value = self.ident(temp, cond)
                alternate = [self.ret(cond, self.wrap_list(value, is_list))]
            return [*pre, self.stmt("condition", cond, condition_stmt=IRCondition(id=self.uid("if"), test=test, consequent=tuple(consequent),
                                                                                 alternate=tuple(alternate)))]

        out.extend(build(0))
        return out

    def block_tail(self, body: list[N], is_list: bool) -> list[IRStatement]:
        self.push_scope("block")
        try:
            out: list[IRStatement] = []
            for stmt in body[:-1]:
                out.extend(self.statement(stmt))
            if body:
                out.extend(self.tail(body[-1], is_list))
            else:
                out.append(self.ret(None, self.pl("list", None, typ="list") if is_list else None))
            return self.with_caps(self.scope, out)
        finally:
            self.pop_scope()

    def statement_with_value(self, node: N, is_list: bool) -> list[IRStatement]:
        """An assignment (or ++, s///, eval) as the last statement: the sub returns what it gives."""
        expr = node.expr
        out = self.statement(node)
        if expr.kind == "assign":
            target = expr.target
            if target.kind == "my" and not target.paren and len(target.vars) == 1:
                target = target.vars[0]
            if target.kind == "var" and target.sigil == "$":
                return [*out, self.ret(node, self.wrap_list(self.variable(target, "$"), is_list))]
            if target.kind == "var" and target.sigil == "@" or target.kind == "my" and len(target.vars) == 1 and target.vars[0].sigil == "@":
                var = target if target.kind == "var" else target.vars[0]
                array = self.variable(var, "@")
                return [*out, self.ret(node, array if is_list else self.pl("len", node, array, typ="int"))]
            if target.kind == "elem":
                return [*out, self.ret(node, self.wrap_list(self.scalar(target), is_list))]
            return [*out, self.ret(node, self.pl("list", node, typ="list") if is_list else None)]
        if expr.kind == "incdec" and expr.target.kind == "var":
            return [*out, self.ret(node, self.wrap_list(self.variable(expr.target, "$"), is_list))] if expr.prefix else \
                self.refuse("UNSUPPORTED_CONSTRUCT", "$x++ comme dernière instruction d'une sub (valeur d'avant) n'est pas pris en charge.", node)
        return [*out, self.ret(node, self.pl("list", node, typ="list") if is_list else None)]

    # -- scopes and captures -----------------------------------------------------------------------------
    def push_scope(self, kind: str) -> None:
        self.scope = Scope(self.scope, kind)

    def pop_scope(self) -> None:
        assert self.scope.parent is not None
        self.scope = self.scope.parent

    def captures_for_write(self, at: N) -> IRExpression:
        """The captures of the current block: created at its start, from those of the block around it."""
        scope = self.scope
        if scope.caps is None:
            scope.caps = free_name("captures", self.fn.taken | self.module_taken)
            self.fn.taken.add(scope.caps)
            scope.needs_caps_init = True
        return self.ident(scope.caps, at, "caps")

    def captures_for_read(self, at: N) -> IRExpression:
        scope: Scope | None = self.scope
        while scope is not None:
            if scope.caps is not None:
                return self.ident(scope.caps, at, "caps")
            if scope.kind in ("sub", "file"):
                break
            scope = scope.parent
        self.refuse("CAPTURE_WITHOUT_MATCH", "$1, $2… sont lus sans motif avant dans la même sub.", at)

    def outer_caps(self, scope: Scope) -> str | None:
        parent = scope.parent
        while parent is not None:
            if parent.caps is not None:
                return parent.caps
            if parent.kind in ("sub", "file"):
                return None
            parent = parent.parent
        return None

    def with_caps(self, scope: Scope, body: list[IRStatement]) -> list[IRStatement]:
        if not scope.needs_caps_init or scope.caps is None:
            return body
        outer = self.outer_caps(scope)
        init = self.pl("caps", None, *([self.ident(outer, None, "caps")] if outer else []), typ="caps")
        return [self.stmt("assignment", None, target=self.ident(scope.caps, None, "caps"), operator="=", expression=init), *body]

    # -- statements ---------------------------------------------------------------------------------------
    def statement(self, node: N) -> list[IRStatement]:
        kind = node.kind
        if kind == "expr":
            return self.expression_statement(node.expr, node)
        if kind == "if":
            return self.if_statement(node)
        if kind == "while":
            if getattr(node, "modifier", False) and node.body[0].kind == "expr" and node.body[0].expr.kind == "call" and node.body[0].expr.name == "do":
                self.refuse("UNSUPPORTED_CONSTRUCT", "do { } while n'est pas pris en charge.", node)
            value = self.take_value()
            test = self.condition(node.cond)
            if value is not None:
                test = self.pl("walrus", node.cond, self.ident(value, node.cond), test, typ=_type(test))
            if node.until:
                test = self.pl("not", node.cond, test, typ="bool")
            body = self.loop_body(node.body, "loop", value)
            return [self.stmt("loop", node, loop_stmt=IRLoop(id=self.uid("loop"), loop_kind="while", condition=test, body=tuple(body)))]
        if kind == "cfor":
            return self.cfor(node)
        if kind == "foreach":
            return self.foreach(node)
        if kind == "bare":
            self.fn.loops.append("block")
            self.fn.values.append(None)
            try:
                self.push_scope("block")
                try:
                    out: list[IRStatement] = []
                    for stmt in node.body:
                        out.extend(self.statement(stmt))
                    return self.with_caps(self.scope, out)
                finally:
                    self.pop_scope()
            finally:
                self.fn.loops.pop()
                self.fn.values.pop()
        if kind == "return":
            if self.fn.sub is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", "return hors d'une sub n'est pas pris en charge.", node)
            if self.fn.in_eval:
                self.refuse("UNSUPPORTED_CONSTRUCT", "return dans eval { … } sort de l'eval, pas de la sub : non pris en charge.", node)
            return [self.ret(node, self.ret_value(node.value, self.fn.sub.is_list))]
        if kind in ("last", "next"):
            if not self.fn.loops:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"{kind} hors d'une boucle n'est pas pris en charge.", node)
            if self.fn.loops[-1] != "loop":
                self.refuse("UNSUPPORTED_CONSTRUCT", f"{kind} dans un bloc nu ou un eval n'est pas pris en charge.", node)
            value = self.fn.values[-1]
            if kind == "last" and value is not None:  # a loop left by last has the value undef
                return [self.stmt("assignment", node, target=self.ident(value, node), operator="=", expression=self.lit(node, None)),
                        self.stmt("break", node)]
            return [self.stmt("break" if kind == "last" else "continue", node)]
        if kind == "sub":
            self.refuse("NESTED_SUB_UNSUPPORTED", "Une sub définie dans un bloc n'est pas prise en charge.", node)
        if kind in ("use", "package"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{kind} au milieu du code n'est pas pris en charge : placez-le en tête du fichier.", node)
        if kind == "forward":
            return []
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Instruction non prise en charge : {kind}.", node)

    def condition(self, node: N) -> IRExpression:
        if node.kind == "assign" or node.kind == "my":
            self.refuse("ASSIGNMENT_IN_CONDITION", "Une affectation dans une condition n'est pas prise en charge : affectez avant.", node)
        return self.scalar(node)

    def if_statement(self, node: N) -> list[IRStatement]:
        pre: list[IRStatement] = []

        def build(index: int) -> list[IRStatement]:
            cond, body = node.clauses[index]
            test = self.hoisted_scalar(cond, pre) if index == 0 else self.condition(cond)
            if node.negate:
                test = self.pl("not", cond, test, typ="bool")
            consequent = self.block(body)
            if index + 1 < len(node.clauses):
                alternate = build(index + 1)
            else:
                alternate = self.block(node.else_body) if node.else_body is not None else []
            return [self.stmt("condition", cond, condition_stmt=IRCondition(id=self.uid("if"), test=test, consequent=tuple(consequent),
                                                                           alternate=tuple(alternate)))]

        built = build(0)
        return [*pre, *built]

    def hoisted_scalar(self, node: N, pre: list[IRStatement]) -> IRExpression:
        """A condition that is an eval { … }: the eval runs before the test."""
        if node.kind == "eval":
            return self.eval_value(node, pre)
        if node.kind == "unop" and node.op == "!" and node.operand.kind == "eval":
            return self.pl("not", node, self.eval_value(node.operand, pre), typ="bool")
        return self.condition(node)

    def block(self, body: list[N]) -> list[IRStatement]:
        self.push_scope("block")
        try:
            out: list[IRStatement] = []
            for stmt in body:
                out.extend(self.statement(stmt))
            return self.with_caps(self.scope, out)
        finally:
            self.pop_scope()

    def loop_body(self, body: list[N], kind: str, value: str | None = None) -> list[IRStatement]:
        self.fn.loops.append(kind)
        self.fn.values.append(value)
        try:
            return self.block(body)
        finally:
            self.fn.loops.pop()
            self.fn.values.pop()

    def take_value(self) -> str | None:
        value, self.fn.pending_value = self.fn.pending_value, None
        return value

    def cfor(self, node: N) -> list[IRStatement]:
        value = self.take_value()
        self.push_scope("block")
        try:
            init: list[IRStatement] = self.expression_statement(node.init, node) if node.init is not None else []
            test = self.condition(node.cond) if node.cond is not None else self.lit(node, True)
            if value is not None:
                if node.cond is None:
                    init.append(self.stmt("assignment", node, target=self.ident(value, node), operator="=", expression=self.lit(node, None)))
                else:
                    test = self.pl("walrus", node.cond, self.ident(value, node.cond), test, typ=_type(test))
            update = self.expression_statement(node.update, node) if node.update is not None else []
            if len(update) > 1:
                self.refuse("UNSUPPORTED_CONSTRUCT", "Mise à jour de boucle for trop complexe.", node)
            body = self.loop_body(node.body, "loop", value)
            loop = IRLoop(id=self.uid("loop"), loop_kind="for", condition=test, body=tuple(body),
                          update_stmt=update[0] if update else None)
            return self.with_caps(self.scope, [*init, self.stmt("loop", node, loop_stmt=loop)])
        finally:
            self.pop_scope()

    def foreach(self, node: N) -> list[IRStatement]:
        value = self.take_value()
        iterable = self.listv(node.list)
        arrays = {n.name for n in _walk_nodes([node.list]) if n.kind == "var" and n.sigil == "@"}
        pre = [] if value is None else [self.stmt("assignment", node, target=self.ident(value, node), operator="=", expression=self.lit(node, False))]
        self.push_scope("block")
        try:
            if node.var is None:
                name = self.new_name("_", "$")
                self.scope.names[("$", "_")] = name
                perl_name = "_"
            else:
                perl_name = node.var.value
                name = self.declare(N("var", node.var, sigil="$", name=perl_name))
            self.check_loop_body(node.body, perl_name, arrays)
            if _is_int_range(iterable) and not self.assigns(node.body, perl_name):
                self.scope.types[name] = "int"  # each value of a range of integer literals is an integer
            body = self.loop_body(node.body, "loop", value)
            loop = IRLoop(id=self.uid("loop"), loop_kind="foreach", iterable=iterable, binding_name=name, body=tuple(body))
            return [*pre, *self.with_caps(self.scope, [self.stmt("loop", node, loop_stmt=loop)])]
        finally:
            self.pop_scope()

    def assigns(self, body: list[N], variable: str) -> bool:
        """Whether the statements change the scalar `variable` (assignment, ++, s///, chomp)."""
        for node in _walk_nodes(body):
            if node.kind in ("assign", "incdec") and node.target.kind == "var" and node.target.name == variable:
                return True
            if node.kind == "subst" and (node.target is None and variable == "_" or node.target is not None and node.target.kind == "var"
                                         and node.target.name == variable):
                return True
            if node.kind == "call" and node.name == "chomp":
                return True
        return False

    def check_loop_body(self, body: list[N], variable: str, arrays: set[str]) -> None:
        """foreach aliases the elements of the array it goes through: the subset refuses what would show it."""
        for node in _walk_nodes(body):
            if node.kind == "assign" and node.target.kind == "var" and node.target.sigil == "$" and node.target.name == variable and arrays:
                self.refuse("ALIAS_UNSUPPORTED", f"Modifier ${variable} modifie le tableau parcouru en Perl : non pris en charge.", node)
            if node.kind == "incdec" and node.target.kind == "var" and node.target.name == variable and arrays:
                self.refuse("ALIAS_UNSUPPORTED", f"Modifier ${variable} modifie le tableau parcouru en Perl : non pris en charge.", node)
            if node.kind == "subst" and (node.target is None and variable == "_" or node.target is not None and node.target.kind == "var"
                                         and node.target.name == variable) and arrays and "r" not in node.flags:
                self.refuse("ALIAS_UNSUPPORTED", f"s/// sur ${variable} modifie le tableau parcouru en Perl : non pris en charge.", node)
            if node.kind == "call" and node.name in ("push", "pop", "shift", "unshift", "splice") and node.args \
                    and node.args[0].kind == "var" and node.args[0].name in arrays:
                self.refuse("ITERATED_ARRAY_MODIFIED", f"Le tableau @{node.args[0].name} est modifié pendant qu'on le parcourt.", node)
            if node.kind == "call" and node.name == "chomp" and node.args and node.args[0].kind == "var" and node.args[0].name == variable and arrays:
                self.refuse("ALIAS_UNSUPPORTED", f"chomp ${variable} modifie le tableau parcouru en Perl : non pris en charge.", node)

    def expression_statement(self, expr: N, at: N) -> list[IRStatement]:
        kind = expr.kind
        if kind == "assign":
            return self.assignment(expr)
        if kind == "my":
            out = []
            for var in expr.vars:
                name = self.declare(var)
                value = self.pl("list", var, typ="list") if var.sigil == "@" else self.lit(var, None)
                out.append(self.stmt("assignment", var, target=self.ident(name, var, "list" if var.sigil == "@" else "any"),
                                     operator="=", expression=value))
            return out
        if kind == "incdec":
            return self.incdec(expr)
        if kind == "subst":
            return self.substitution(expr)
        if kind == "eval":
            pre: list[IRStatement] = []
            self.eval_value(expr, pre, keep=False)
            return pre
        if kind == "binop" and expr.op in ("||", "&&", "//") and expr.left.kind == "eval":
            pre = []
            value = self.eval_value(expr.left, pre)
            right = self.statement_or_expr(expr.right)
            op = {"||": "or", "&&": "and", "//": "dor"}[expr.op]
            test = value if op != "dor" else self.pl("is_defined", expr, value, typ="bool")
            if op == "or":
                test = self.pl("not", expr, test, typ="bool")
            return [*pre, self.stmt("condition", expr, condition_stmt=IRCondition(id=self.uid("if"), test=test, consequent=tuple(right)))]
        if kind == "binop" and expr.op in ("||", "&&", "//") and self.is_statement_like(expr.right):
            test = self.scalar(expr.left)
            if expr.op == "||":
                test = self.pl("not", expr, test, typ="bool")
            elif expr.op == "//":
                test = self.pl("not", expr, self.pl("is_defined", expr, test, typ="bool"), typ="bool")
            return [self.stmt("condition", expr, condition_stmt=IRCondition(id=self.uid("if"), test=test,
                                                                           consequent=tuple(self.statement_or_expr(expr.right))))]
        if kind == "call" and expr.name in ("chomp",):
            return self.chomp(expr)
        if kind == "call" and expr.name == "undef" and expr.args:
            target = expr.args[0]
            if target.kind == "var" and target.sigil == "$":
                return [self.stmt("assignment", expr, target=self.variable(target, "$", write=True), operator="=", expression=self.lit(expr, None))]
            if target.kind == "var" and target.sigil == "@":
                return [self.stmt("expression", expr, expression=self.pl("clear", expr, self.variable(target, "@")))]
            self.refuse("UNSUPPORTED_CONSTRUCT", "undef de cette expression n'est pas pris en charge.", expr)
        if kind == "call" and expr.name == "exit":
            code = self.scalar(expr.args[0]) if expr.args else self.lit(expr, 0)
            return [self.stmt("expression", expr, expression=self.pl("exit", expr, code))]
        if kind in ("num", "str") and self.fn.is_module:
            return []
        value = self.scalar(expr, statement=True)
        return [self.stmt("expression", at, expression=value)]

    def is_statement_like(self, node: N) -> bool:
        return node.kind == "call" and node.name in ("die", "print", "say", "printf", "warn", "push", "unshift") \
            or node.kind in ("assign", "incdec")

    def statement_or_expr(self, node: N) -> list[IRStatement]:
        if node.kind in ("assign", "incdec"):
            return self.expression_statement(node, node)
        return [self.stmt("expression", node, expression=self.scalar(node, statement=True))]

    def chomp(self, expr: N) -> list[IRStatement]:
        if len(expr.args) != 1 or expr.args[0].kind != "var" or expr.args[0].sigil != "$":
            self.refuse("UNSUPPORTED_CONSTRUCT", "chomp n'est pris en charge que sur une variable scalaire : chomp($x);.", expr)
        target = self.variable(expr.args[0], "$", write=True)
        return [self.stmt("assignment", expr, target=target, operator="=", expression=self.pl("chomp", expr, self.variable(expr.args[0], "$"), typ="any"))]

    def incdec(self, expr: N) -> list[IRStatement]:
        op = "incr" if expr.op == "++" else "decr"
        target = expr.target
        if target.kind == "var" and target.sigil == "$":
            value = self.pl(op, expr, self.variable(target, "$"))
            return [self.stmt("assignment", expr, target=self.variable(target, "$", write=True), operator="=", expression=value)]
        if target.kind == "elem":
            self.check_pure(target.index)
            array = self.variable(N("var", target, sigil="@", name=target.name), "@")
            index = self.scalar(target.index)
            value = self.pl(op, expr, self.pl("elem", target, array, index))
            return [self.stmt("expression", expr, expression=self.pl("store", expr, array, self.scalar(target.index), value, *self.where(expr)))]
        self.refuse("UNSUPPORTED_CONSTRUCT", f"{expr.op} sur cette expression n'est pas pris en charge.", expr)

    def check_pure(self, node: N) -> None:
        for item in _walk_nodes([node]):
            if item.kind in ("call", "assign", "incdec", "subst", "eval"):
                if item.kind == "call" and item.name in ("length", "scalar", "int", "abs"):
                    continue
                self.refuse("UNSUPPORTED_CONSTRUCT", "Un indice qui appelle une fonction ou modifie une variable n'est pas pris en charge ici.", item)

    def assignment(self, expr: N) -> list[IRStatement]:
        op, target, value = expr.op, expr.target, expr.value
        if value.kind == "assign":  # $a = $b = 0
            if op != "=":
                self.refuse("ASSIGNMENT_IN_EXPRESSION", "Affectation composée enchaînée non prise en charge.", expr)
            inner = self.assignment(value)
            source = value.target
            if source.kind == "my" and len(source.vars) == 1 and not source.paren:
                source = source.vars[0]
            if source.kind != "var" or source.sigil != "$":
                self.refuse("ASSIGNMENT_IN_EXPRESSION", "Affectation enchaînée : seule $a = $b = valeur est prise en charge.", expr)
            return [*inner, *self.assignment(N("assign", expr, op="=", target=target, value=source))]
        inner = value.items[0] if value.kind == "list" and len(value.items) == 1 else value
        if inner.kind == "subst" and "r" not in inner.flags and op == "=":  # my $n = ($s =~ s/a/b/g): the number of replacements
            single = target.vars[0] if target.kind == "my" and not target.paren and len(target.vars) == 1 else target
            if single.kind != "var" or single.sigil != "$":
                self.refuse("UNSUPPORTED_CONSTRUCT", "Le nombre de remplacements de s/// ne s'affecte qu'à un scalaire.", expr)
            changes = self.substitution(inner)
            count = self.declare(single) if target.kind == "my" else self.variable(single, "$", write=True).raw
            holder = changes[0].target
            assert holder is not None
            fixed = replace(changes[0], target=replace(holder, operands=(holder.operands[0], self.ident(count, expr))))
            return [fixed]
        if value.kind == "eval" and op == "=":
            pre: list[IRStatement] = []
            result = self.eval_value(value, pre)
            return [*pre, *self.assign_value(expr, target, result)]
        if target.kind == "my":
            if target.our:
                self.refuse("UNSUPPORTED_CONSTRUCT", "our n'est pris en charge que pour @EXPORT, @EXPORT_OK et $VERSION.", target)
            if op != "=":
                self.refuse("PARSE_ERROR", f"my … {op} n'a pas de sens.", expr)
            if target.paren or len(target.vars) > 1:
                values = self.listv(value)
                names = [self.declare(v) for v in target.vars]
                return self.list_assignment(expr, names, [v.sigil for v in target.vars], values)
            var = target.vars[0]
            if var.sigil == "@":
                values = self.listv(value)
                name = self.declare(var)
                return [self.stmt("assignment", expr, target=self.ident(name, var, "list"), operator="=", expression=self.copy_list(values))]
            scalar_value = self.scalar(value)
            name = self.declare(var)
            return [self.stmt("assignment", expr, target=self.ident(name, var, _type(scalar_value)), operator="=", expression=scalar_value)]
        if target.kind == "list":
            if op != "=":
                self.refuse("PARSE_ERROR", f"(…) {op} n'est pas pris en charge.", expr)
            names, sigils = [], []
            for item in target.items:
                if item.kind != "var" or item.sigil not in ("$", "@"):
                    self.refuse("UNSUPPORTED_CONSTRUCT", "Affectation de liste : seules des variables sont prises en charge à gauche.", item)
                names.append(self.variable(item, item.sigil, write=True).raw)
                sigils.append(item.sigil)
            values = self.listv(value)
            items = value.items if value.kind == "list" else None
            if items is not None and len(items) == len(names) and all(s == "$" for s in sigils) and not any(self.is_list_expr(i) for i in items):
                return [self.stmt("assignment", expr, target=self.e("array", expr, operands=tuple(self.ident(n, expr) for n in names)),
                                  operator="=", expression=self.e("array", expr, operands=tuple(self.scalar(i) for i in items)))]
            return self.list_assignment(expr, names, sigils, values)
        if target.kind == "var" and target.sigil == "@":
            if op != "=":
                if op == "x=":
                    self.refuse("UNSUPPORTED_CONSTRUCT", "@t x= n n'est pas pris en charge.", expr)
                self.refuse("PARSE_ERROR", f"@t {op} … n'a pas de sens.", expr)
            values = self.listv(value)
            return [self.stmt("assignment", expr, target=self.variable(target, "@", write=True), operator="=", expression=self.copy_list(values))]
        if target.kind == "var" and target.sigil == "$#":
            self.refuse("UNSUPPORTED_CONSTRUCT", "Affecter $#t (taille du tableau) n'est pas pris en charge.", expr)
        if target.kind in ("var", "elem"):
            if target.kind == "var" and target.sigil != "$":
                self.refuse("UNSUPPORTED_CONSTRUCT", "Affectation non prise en charge.", expr)
            if target.kind == "var" and (target.name == "_" or target.name.isdigit() or target.name == "@") and not self.writable_topic(target):
                self.refuse("UNSUPPORTED_CONSTRUCT", f"Affecter ${target.name} n'est pas pris en charge.", expr)
            if target.kind == "var" and target.name == "|" and op == "=":
                return []  # $| = 1: autoflush, which the translation does anyway
            return self.assign_value(expr, target, None)
        self.refuse("UNSUPPORTED_CONSTRUCT", "Affectation à cette expression non prise en charge.", expr)

    def writable_topic(self, target: N) -> bool:
        return target.name == "_" and self.scope.lookup(("$", "_")) is not None

    def assign_value(self, expr: N, target: N, ready: IRExpression | None) -> list[IRStatement]:
        """$x = v, $x op= v, $t[i] = v, $t[i] op= v."""
        op = expr.op
        if target.kind == "my":
            var = target.vars[0]
            name = self.declare(var)
            return [self.stmt("assignment", expr, target=self.ident(name, var), operator="=", expression=ready)]
        if target.kind == "list":
            self.refuse("UNSUPPORTED_CONSTRUCT", "(…) = eval { … } n'est pas pris en charge.", expr)
        current = self.scalar(target)
        if ready is not None:
            value = ready
        elif op == "=":
            value = self.scalar(expr.value)
        elif op in ("||=", "&&=", "//="):
            right = self.scalar(expr.value)
            store = self.store(expr, target, right)
            test = {"||=": self.pl("not", expr, current, typ="bool"), "&&=": current,
                    "//=": self.pl("not", expr, self.pl("is_defined", expr, current, typ="bool"), typ="bool")}[op]
            return [self.stmt("condition", expr, condition_stmt=IRCondition(id=self.uid("if"), test=test, consequent=tuple(store)))]
        else:
            value = self.binary(op[:-1], current, self.scalar(expr.value), expr)
        if target.kind == "elem":
            self.check_pure(target.index)
        return self.store(expr, target, value)

    def store(self, at: N, target: N, value: IRExpression) -> list[IRStatement]:
        if target.kind == "var":
            return [self.stmt("assignment", at, target=self.variable(target, "$", write=True), operator="=", expression=value)]
        array = self.variable(N("var", target, sigil="@", name=target.name), "@")
        return [self.stmt("expression", at, expression=self.pl("store", at, array, self.scalar(target.index), value, *self.where(at)))]

    def list_assignment(self, at: N, names: list[str], sigils: list[str], values: IRExpression) -> list[IRStatement]:
        for index, sigil in enumerate(sigils):
            if sigil == "@" and index != len(sigils) - 1:
                self.refuse("UNSUPPORTED_CONSTRUCT", "Un tableau ne peut être que le dernier élément d'une affectation de liste.", at)
        rest = sigils[-1] == "@"
        count = len(names) - (1 if rest else 0)
        targets = [self.ident(n, at, "list" if s == "@" else "any") for n, s in zip(names, sigils, strict=True)]
        if rest:
            targets[-1] = self.pl("spread", at, targets[-1])
        value = self.pl("assign_list", at, values, self.lit(at, count), self.lit(at, rest), typ="list")
        return [self.stmt("assignment", at, target=self.e("array", at, operands=tuple(targets)), operator="=", expression=value)]

    def copy_list(self, values: IRExpression) -> IRExpression:
        """@a = LIST: a new array (an array assigned to another is copied)."""
        if values.kind == "call" and values.raw == "list":
            return values
        return self.pl("list", None, self.pl("spread", None, values), typ="list")

    def substitution(self, expr: N) -> list[IRStatement]:
        if "r" in expr.flags:
            return [self.stmt("expression", expr, expression=self.scalar(expr))]
        target = expr.target if expr.target is not None else N("var", expr, sigil="$", name="_")
        first: list[IRStatement] = []
        if target.kind == "list" and len(target.items) == 1 and target.items[0].kind == "assign" and target.items[0].op == "=":
            copy = target.items[0]  # (my $t = $s) =~ s/…//: the copy, then the substitution on it
            single = copy.target.vars[0] if copy.target.kind == "my" and not copy.target.paren and len(copy.target.vars) == 1 else copy.target
            if single.kind == "var" and single.sigil == "$":
                first = self.assignment(copy)
                target = single
        if target.kind != "var" or target.sigil != "$":
            self.refuse("UNSUPPORTED_CONSTRUCT", "s/// n'est pris en charge que sur une variable scalaire.", expr)
        if target.name == "_" and self.scope.lookup(("$", "_")) is None:
            self.refuse("UNDEFINED_VARIABLE", "s/// sans =~ agit sur $_, qui n'existe pas ici.", expr)
        call = self.subst_call(expr, self.variable(target, "$"))
        holder = self.e("array", expr, operands=(self.variable(target, "$", write=True), self.ident("_", expr)))
        return [*first, self.stmt("assignment", expr, target=holder, operator="=", expression=call)]

    def subst_call(self, expr: N, value: IRExpression) -> IRExpression:
        pattern = self.regex(expr, expr.pattern, expr.flags, "gr")
        replacement = self.replacement(expr)
        every = self.lit(expr, "g" in expr.flags)
        return self.pl("subst", expr, pattern, value, replacement, every, self.captures_for_write(expr), typ="list")

    def replacement(self, expr: N) -> IRExpression:
        """The replacement of s///: a function of the groups of the match ($1… in it)."""
        from .lexer import Token
        from .parser import Parser, interpolate

        groups = free_name("groups", self.fn.taken | self.module_taken)
        parts = interpolate(expr.replacement, expr.line, expr.col, Parser([Token("eof", "", expr.line, expr.col)]))
        pieces: list[IRExpression] = []
        for part in parts:
            if isinstance(part, str):
                pieces.append(self.text(expr, part))
            elif part.kind == "var" and part.sigil == "$" and part.name.isdigit():
                pieces.append(self.pl("group", expr, self.ident(groups, expr, "caps"), self.lit(expr, int(part.name)), typ="any"))
            elif part.kind == "var" and part.sigil == "$" and part.name == "&":
                pieces.append(self.pl("group", expr, self.ident(groups, expr, "caps"), self.lit(expr, 0), typ="any"))
            else:
                pieces.append(self.interp_part(part))
        body = self.pl("interp", expr, *pieces, typ="str") if len(pieces) != 1 or pieces[0].kind != "literal" else pieces[0]
        if not pieces:
            body = self.lit(expr, "")
        return self.pl("lambda", expr, self.ident(groups, expr), body)

    def eval_value(self, node: N, pre: list[IRStatement], keep: bool = True) -> IRExpression:
        """eval { … }: a try, whose value is that of its last statement (undef when it dies); $@ gets the message."""
        err = self.err_var()
        result = ""  # the variable of its value, when it is kept
        if keep:
            result = free_name("result", self.fn.taken | self.module_taken)
            self.fn.taken.add(result)
        self.fn.in_eval += 1
        self.fn.loops.append("eval")
        self.fn.values.append(None)
        self.push_scope("block")
        try:
            body: list[IRStatement] = []
            for stmt in node.body[:-1] if keep else node.body:
                body.extend(self.statement(stmt))
            if keep and node.body:
                last = node.body[-1]
                if last.kind == "expr" and last.expr.kind not in ("assign", "my", "incdec", "subst", "eval"):
                    body.append(self.stmt("assignment", last, target=self.ident(result, last), operator="=", expression=self.scalar(last.expr)))
                else:
                    body.extend(self.statement(last))
                    body.append(self.stmt("assignment", last, target=self.ident(result, last), operator="=", expression=self.lit(last, None)))
            elif keep:
                body.append(self.stmt("assignment", node, target=self.ident(result, node), operator="=", expression=self.lit(node, None)))
            body = self.with_caps(self.scope, body)
        finally:
            self.pop_scope()
            self.fn.loops.pop()
            self.fn.values.pop()
            self.fn.in_eval -= 1
        body.append(self.stmt("assignment", node, target=self.ident(err, node, "str"), operator="=", expression=self.lit(node, "")))
        catch = []
        if keep:
            catch.append(self.stmt("assignment", node, target=self.ident(result, node), operator="=", expression=self.lit(node, None)))
        pre.append(self.stmt("exception", node, exception_stmt=IRException(id=self.uid("try"), action="try_catch", binding_name=err,
                                                                          try_body=tuple(body), catch_body=tuple(catch))))
        return self.ident(result, node) if result else self.lit(node, None)

    def err_var(self) -> str:
        if self.fn.err is None:
            self.fn.err = free_name("eval_error", self.fn.taken | self.module_taken)
            self.fn.taken.add(self.fn.err)
        return self.fn.err

    # -- expressions: scalar context ------------------------------------------------------------------
    def scalar(self, node: N, statement: bool = False) -> IRExpression:
        kind = node.kind
        if kind == "num":
            return self.number(node)
        if kind == "str":
            return self.text(node, node.value)
        if kind == "interp":
            return self.interpolation(node)
        if kind == "words":
            return self.text(node, node.words[-1]) if node.words else self.lit(node, None)
        if kind == "var":
            return self.scalar_var(node)
        if kind == "elem":
            if node.name == "_":
                self.refuse("ARGS_UNSUPPORTED", "$_[i] n'est pas pris en charge.", node)
            array = self.variable(N("var", node, sigil="@", name=node.name), "@")
            if node.index.kind == "num" and node.index.numkind == "int" and int(node.index.value) >= 0:
                return self.pl("elem", node, array, self.number(node.index))
            return self.pl("elem", node, array, self.scalar(node.index))
        if kind == "binop":
            return self.binop(node)
        if kind == "unop":
            if node.op == "!":
                return self.pl("not", node, self.scalar(node.operand), typ="bool")
            operand = node.operand
            if operand.kind == "num":
                value = self.number(operand)
                if value.literal_type == "int":
                    number = -int(value.raw)
                    return self.lit(node, number) if number >= -(2 ** 63) else self.lit(node, float(number))
                return self.lit(node, -float(value.raw))
            return self.pl("neg", node, self.scalar(operand))
        if kind == "ternary":
            return self.e("conditional", node, "", "any", operands=(self.scalar(node.cond), self.scalar(node.yes), self.scalar(node.no)))
        if kind == "list":
            items = node.items
            if not items:
                return self.lit(node, None)
            if len(items) == 1:
                return self.scalar(items[0])
            if any(i.kind in ("call", "assign", "incdec", "subst", "eval") for i in items[:-1]):
                self.refuse("UNSUPPORTED_CONSTRUCT", "Une liste en contexte scalaire (opérateur virgule) n'est pas prise en charge ici.", node)
            return self.scalar(items[-1])
        if kind == "range":
            self.refuse("UNSUPPORTED_CONSTRUCT", "L'intervalle .. en contexte scalaire (bascule) n'est pas pris en charge.", node)
        if kind == "call":
            return self.call(node, "scalar")
        if kind == "match":
            if "g" in node.flags:
                self.refuse("UNSUPPORTED_CONSTRUCT", "m//g en contexte scalaire (recherche suivante) n'est pas pris en charge.", node)
            value = self.match_target(node)
            result = self.pl("match", node, self.regex(node, node.pattern, node.flags, ""), value, self.captures_for_write(node), typ="bool")
            return self.pl("not", node, result, typ="bool") if node.negate else result
        if kind == "subst":
            if "r" not in node.flags:
                self.refuse("UNSUPPORTED_CONSTRUCT", "s/// dans une expression n'est pas pris en charge : écrivez-le comme une instruction "
                            "(ou s///r).", node)
            value = self.match_target(node)
            return self.pl("item0", node, self.subst_call(node, value), typ="str")
        if kind == "magic":
            if node.name == "__FILE__":
                return self.ident("_PL_FILE", node, "str", operator="plfile")
            return self.lit(node, node.line)
        if kind == "incdec":
            self.refuse("INCDEC_IN_EXPRESSION", f"{node.op} à l'intérieur d'une expression n'est pas pris en charge : écrivez-le sur sa propre ligne.", node)
        if kind == "assign":
            self.refuse("ASSIGNMENT_IN_EXPRESSION", "Une affectation à l'intérieur d'une expression n'est pas prise en charge.", node)
        if kind == "my":
            self.refuse("UNSUPPORTED_CONSTRUCT", "my à l'intérieur d'une expression n'est pas pris en charge.", node)
        if kind == "eval":
            self.refuse("UNSUPPORTED_CONSTRUCT", "eval { … } n'est pris en charge que comme instruction, condition ou valeur affectée.", node)
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Expression non prise en charge : {kind}.", node)

    def text(self, at: N, value: str) -> IRExpression:
        """A string of the source. Without `use utf8`, Perl reads the bytes of the file: "é" is two characters (the bytes
        of its UTF-8), which the translation keeps (operator "bytes": the generator writes _pl_b("é"))."""
        if value.isascii():
            return self.lit(at, value)
        if self.utf8:
            self.refuse("NON_ASCII_STRING", "Les chaînes non ASCII sous use utf8 ne sont pas prises en charge : Perl les écrirait "
                        "en Latin-1 (sans binmode). Retirez use utf8 : Perl garde alors les octets UTF-8 du fichier.", at)
        view = value.encode("utf-8", "surrogatepass").decode("latin-1")
        return self.e("literal", at, view, "str", literal_type="string", operator="bytes")

    def number(self, node: N) -> IRExpression:
        text = node.value
        if node.numkind == "int":
            value = int(text)
            return self.lit(node, value) if value <= 2 ** 64 - 1 else self.lit(node, float(value))
        try:
            number = float(text)
        except OverflowError:
            number = float("inf")
        return self.lit(node, number)

    def scalar_var(self, node: N) -> IRExpression:
        sigil, name = node.sigil, node.name
        if sigil == "@":
            return self.pl("len", node, self.variable(node, "@"), typ="int")
        if sigil == "$#":
            if name == "_":
                self.refuse("ARGS_UNSUPPORTED", "$#_ n'est pas pris en charge.", node)
            return self.pl("last_index", node, self.variable(N("var", node, sigil="@", name=name), "@"), typ="int")
        if name.isdigit():
            if name == "0":
                self.refuse("UNSUPPORTED_CONSTRUCT", "$0 (nom du programme) n'est pas pris en charge.", node)
            return self.pl("group", node, self.captures_for_read(node), self.lit(node, int(name)))
        if name == "@":
            if self.fn.err is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", "$@ n'est pris en charge qu'après un eval { … } de la même sub.", node)
            return self.ident(self.fn.err, node, "str")
        if name == "_":
            if self.scope.lookup(("$", "_")) is None:
                self.refuse("UNDEFINED_VARIABLE", "$_ n'existe ici que dans une boucle for, map ou grep.", node)
            return self.variable(node, "$")
        if name in ("!", ",", "/", "\\", ";", "&", "`", "'", "+", "^", "|", "0"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"La variable spéciale ${name} n'est pas prise en charge.", node)
        return self.variable(node, "$")

    def interpolation(self, node: N) -> IRExpression:
        pieces = []
        for part in node.parts:
            if isinstance(part, str):
                pieces.append(self.text(node, part))
            else:
                pieces.append(self.interp_part(part))
        if not pieces:
            return self.lit(node, "")
        if len(pieces) == 1 and pieces[0].kind == "literal":
            return pieces[0]
        return self.pl("interp", node, *pieces, typ="str")

    def interp_part(self, part: N) -> IRExpression:
        if part.kind == "var" and part.sigil == "@":
            return self.pl("interp_list", part, self.variable(part, "@"), typ="str")
        return self.scalar(part)

    def binop(self, node: N) -> IRExpression:
        op = node.op
        if op in ("||", "&&", "//"):
            left, right = self.scalar(node.left), self.scalar(node.right)
            return self.pl({"||": "or", "&&": "and", "//": "dor"}[op], node, left, right, typ="any")
        if op == "x":
            if node.left.kind == "list" and getattr(node.left, "parens", False):
                self.refuse("CONTEXT_UNSUPPORTED", "(liste) x n en contexte scalaire n'est pas pris en charge.", node)
            return self.pl("repeat", node, self.scalar(node.left), self.scalar(node.right), typ="str")
        return self.binary(op, self.scalar(node.left), self.scalar(node.right), node)

    def binary(self, op: str, left: IRExpression, right: IRExpression, at: N) -> IRExpression:
        if op in _NUMERIC_OPS:
            return self.pl(_NUMERIC_OPS[op], at, left, right, typ="num")
        if op == "/":
            return self.pl("div", at, left, right, *self.where(at), typ="num")
        if op == "%":
            return self.pl("mod", at, left, right, *self.where(at), typ="num")
        if op == ".":
            parts = [*(left.operands[1:] if left.kind == "call" and left.raw == "cat" else [left]), right]
            return self.pl("cat", at, *parts, typ="str")
        if op == "x":
            return self.pl("repeat", at, left, right, typ="str")
        if op in _COMPARE:
            return self.pl(_COMPARE[op], at, left, right, typ="int" if op in ("<=>", "cmp") else "bool")
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Opérateur non pris en charge : {op}.", at)

    def match_target(self, node: N) -> IRExpression:
        if node.target is not None:
            return self.scalar(node.target)
        if self.scope.lookup(("$", "_")) is None:
            self.refuse("UNDEFINED_VARIABLE", "Un motif sans =~ s'applique à $_, qui n'existe pas ici.", node)
        return self.variable(N("var", node, sigil="$", name="_"), "$")

    def regex(self, at: N, pattern: str, flags: str, allowed: str) -> IRExpression:
        try:
            python, re_flags = convert(pattern, flags, allowed)
        except RegexRefused as exc:
            self.refuse("REGEX_UNSUPPORTED", exc.message, at)
        return self.pl("regex", at, self.text(at, python), self.lit(at, int(re_flags)), typ="regex")

    # -- expressions: list context ----------------------------------------------------------------------
    def listv(self, node: N) -> IRExpression:
        """An expression in list context: a Python list (or an iterable for a range)."""
        kind = node.kind
        if kind == "list":
            return self.pl("list", node, *[self.item(i) for i in node.items], typ="list")
        if kind == "var" and node.sigil == "@":
            if node.name == "_":
                self.refuse("ARGS_UNSUPPORTED", "@_ n'est pris en charge qu'en tête de sub.", node)
            return self.variable(node, "@")
        if kind == "words":
            return self.pl("list", node, *[self.text(node, w) for w in node.words], typ="list")
        if kind == "range":
            return self.pl("range", node, self.scalar(node.low), self.scalar(node.high), typ="list")
        if kind == "ternary":
            return self.e("conditional", node, "", "list", operands=(self.scalar(node.cond), self.listv(node.yes), self.listv(node.no)))
        if kind == "binop" and node.op == "x" and node.left.kind == "list" and getattr(node.left, "parens", False):
            return self.pl("repeat_list", node, self.listv(node.left), self.scalar(node.right), typ="list")
        if kind == "call":
            return self.call(node, "list")
        if kind == "match":
            value = self.match_target(node)
            regex = self.regex(node, node.pattern, node.flags, "g")
            if node.negate:
                return self.pl("list", node, self.scalar(node), typ="list")
            if "g" in node.flags:
                return self.pl("match_all", node, regex, value, self.captures_for_write(node), typ="list")
            return self.pl("match_list", node, regex, value, self.captures_for_write(node), typ="list")
        return self.pl("list", node, self.scalar(node), typ="list")

    def item(self, node: N) -> IRExpression:
        """An element of a list: a list inside it is flattened."""
        if self.is_list_expr(node) or node.kind == "match" and ("g" in node.flags or not node.negate):
            return self.pl("spread", node, self.listv(node), typ="list")  # a match in a list gives its groups, () when it fails
        if node.kind == "call" and id(node) not in self.print_direct:
            info = self.sub_by_name(node.name)
            if info is not None and info.maybe_empty and (node.name in self.subs or node.name in self.imported or "::" in node.name):
                self.call(node, "list")  # refused: an element of a list is in list context, where return; gives nothing
        return self.scalar(node)

    def args(self, nodes: list[N]) -> list[IRExpression]:
        return [self.item(n) for n in nodes]

    # -- calls --------------------------------------------------------------------------------------------
    def call(self, node: N, context: str) -> IRExpression:
        name = node.name
        info = self.sub_by_name(name)
        if info is not None and (name in self.subs or name in self.imported or "::" in name):
            return self.user_call(node, info, context)
        if name in self.constants and not node.args:
            return self.ident(self.constants[name], node, "any", operator="const")
        if name in self.imported and self.imported[name][2] == "const" and not node.args:
            return self.ident(python_function_name(name), node, "any", operator="const")
        if name in _REFUSED_FUNCTIONS:
            self.refuse(*_REFUSED_FUNCTIONS[name], at=node)
        if name in _LIST_UTIL or name in _POSIX:
            if name in self.list_util or name in self.posix:
                return self.library_call(node, context)
            module = "List::Util" if name in _LIST_UTIL else "POSIX"
            self.refuse("UNDEFINED_SUB", f"{name} n'est pas importée : ajoutez use {module} qw({name});.", node)
        method = getattr(self, f"builtin_{name}", None)
        if method is not None:
            result: IRExpression = method(node, context)
            if context == "list" and _type(result) != "list":
                return self.pl("list", node, result, typ="list")
            return result
        if "::" in name:
            self.refuse("UNDEFINED_SUB", f"Sub inconnue : {name} (paquet non chargé par use).", node)
        self.refuse("UNDEFINED_SUB", f"Sub ou fonction non prise en charge : {name}.", node)

    def user_call(self, node: N, info: SubInfo, context: str) -> IRExpression:
        args = self.args(node.args)
        spread = any(a.kind == "call" and a.raw == "spread" for a in args)
        if info.signature:
            required = sum(1 for p in info.params if p.sigil == "$" and p.default is None)
            maximum = None if any(p.sigil == "@" for p in info.params) else len(info.params)
            if spread and maximum is not None:
                self.refuse("ARITY_MISMATCH", f"{info.name} a une signature : l'appeler avec une liste n'est pas pris en charge.", node)
            if not spread and (len(args) < required or maximum is not None and len(args) > maximum):
                self.refuse("ARITY_MISMATCH", f"{info.name} attend {required if maximum == required else f'{required} à {maximum}'} arguments, "
                            f"reçoit {len(args)} : Perl s'arrêterait (Too many/few arguments).", node)
        if info.path == self.path:
            self.calls.setdefault(info.name, []).append((len(args), spread))
        if "::" in node.name:
            package = node.name.rpartition("::")[0]
            callee = self.e("identifier", node, f"{module_alias(package)}.{info.python}", operator="qualified")
            self.qualified_used.add(package)
        elif info.path != self.path:
            callee = self.e("identifier", node, python_function_name(node.name), operator="fn")
        else:
            callee = self.e("identifier", node, info.python, operator="fn")
        result = self.e("call", node, info.python, "list" if info.is_list else "any", operands=(callee, *args), operator="fn")
        if context == "scalar" and info.is_list:
            self.refuse("CONTEXT_UNSUPPORTED", f"{info.name} rend une liste : l'appeler en contexte scalaire n'est pas pris en charge "
                        "(Perl donnerait le dernier élément ou le nombre d'éléments).", node)
        if context == "list" and not info.is_list:
            if info.maybe_empty and id(node) not in self.print_direct:
                self.refuse("CONTEXT_UNSUPPORTED", f"{info.name} peut finir par return; (la liste vide en contexte de liste, undef sinon) : "
                            "l'appeler en contexte de liste n'est pris en charge que dans print ou say.", node,
                            "Écrivez return undef; ou appelez-la en contexte scalaire : my $v = f(...);.")
            return self.pl("list", node, result, typ="list")
        return result

    def library_call(self, node: N, context: str) -> IRExpression:
        name = node.name
        if name in ("first", "any", "all", "none"):
            if node.block is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"{name} attend un bloc : {name} {{ … }} @liste.", node)
            fn = self.block_lambda(node.block, ["_"])
            items = self.pl("list", node, *self.args(node.args), typ="list")
            result = self.pl(name if name != "first" else "first", node, fn, items, typ="bool" if name != "first" else "any")
            return result
        if name == "reduce":
            if node.block is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", "reduce attend un bloc : reduce { $a + $b } @liste.", node)
            fn = self.block_lambda(node.block, ["a", "b"])
            return self.pl("reduce", node, fn, self.pl("list", node, *self.args(node.args), typ="list"))
        if node.block is not None:
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{name} ne prend pas de bloc.", node)
        if name in ("floor", "ceil"):
            self.arity(node, 1, 1)
            return self.pl(name, node, self.scalar(node.args[0]), typ="num")
        if name == "fmod":
            self.arity(node, 2, 2)
            return self.pl("fmod", node, self.scalar(node.args[0]), self.scalar(node.args[1]), typ="num")
        args = self.args(node.args)
        if name in ("uniq", "uniqnum"):
            if context == "scalar":
                return self.pl("len", node, self.pl("uniq", node, *args, typ="list"), typ="int")
            return self.pl("uniq", node, *args, typ="list")
        return self.pl(name, node, *args, typ="any")

    def block_lambda(self, block: N, params: list[str]) -> IRExpression:
        """The block of sort, map, grep, first…: one expression, a function of $_ (or of $a and $b)."""
        body = block.body
        if len(body) != 1 or body[0].kind != "expr":
            self.refuse("BLOCK_UNSUPPORTED", "Le bloc doit contenir une seule expression.", block)
        saved_sort = dict(self.fn.sort_vars)
        self.push_scope("block")
        try:
            names = []
            for param in params:
                if param == "_":
                    name = self.new_name("_", "$")
                    self.scope.names[("$", "_")] = name
                else:
                    if self.scope.lookup(("$", param)) is not None:
                        self.refuse("SORT_VARIABLE", f"Une variable my ${param} masque la variable de tri ${param}.", block)
                    name = free_name(param, self.fn.taken | self.module_taken)
                    self.fn.sort_vars[param] = name
                names.append(name)
            expr = body[0].expr
            if any(n.kind in ("assign", "incdec", "subst", "match") for n in _walk_nodes([expr])):
                self.refuse("BLOCK_UNSUPPORTED", "Le bloc ne peut ni affecter de variable ni appliquer de motif.", block)
            value = self.scalar(expr)
            return self.pl("lambda", block, *[self.ident(n, block) for n in names], value)
        finally:
            self.pop_scope()
            self.fn.sort_vars = saved_sort

    def block_list_lambda(self, block: N) -> IRExpression:
        """A map block whose value is a list."""
        body = block.body
        if len(body) != 1 or body[0].kind != "expr":
            self.refuse("BLOCK_UNSUPPORTED", "Le bloc de map doit contenir une seule expression.", block)
        self.push_scope("block")
        try:
            name = self.new_name("_", "$")
            self.scope.names[("$", "_")] = name
            expr = body[0].expr
            if any(n.kind in ("assign", "incdec", "subst", "match") for n in _walk_nodes([expr])):
                self.refuse("BLOCK_UNSUPPORTED", "Le bloc ne peut ni affecter de variable ni appliquer de motif.", block)
            return self.pl("lambda", block, self.ident(name, block), self.listv(expr))
        finally:
            self.pop_scope()

    def arity(self, node: N, minimum: int, maximum: int | None) -> None:
        count = len(node.args)
        if count < minimum or maximum is not None and count > maximum:
            expected = str(minimum) if minimum == maximum else f"{minimum} à {maximum}" if maximum is not None else f"au moins {minimum}"
            self.refuse("ARITY_MISMATCH", f"{node.name} attend {expected} argument(s), reçoit {count}.", node)

    def topic_or_arg(self, node: N) -> IRExpression:
        if node.args:
            return self.scalar(node.args[0])
        return self.scalar(N("var", node, sigil="$", name="_"))

    # Built-in functions, one method each: builtin_<name>(node, context).
    def builtin_print(self, node: N, context: str) -> IRExpression:
        return self.output(node, "print")

    def builtin_say(self, node: N, context: str) -> IRExpression:
        if not self.say:
            self.refuse("UNSUPPORTED_CONSTRUCT", "say demande use feature 'say'; ou use v5.10; (ou plus récent).", node)
        return self.output(node, "say")

    def builtin_printf(self, node: N, context: str) -> IRExpression:
        if not node.args:
            self.refuse("ARITY_MISMATCH", "printf attend un format.", node)
        self.check_format(node.args[0])
        return self.output(node, "printf")

    def output(self, node: N, name: str) -> IRExpression:
        """print and say: an empty list and undef print the same nothing (printf does not: an argument would move)."""
        if name != "printf":
            self.print_direct.update(id(a) for a in node.args if a.kind == "call")
        args = self.args(node.args) if node.args else [self.topic_or_arg(node)]
        handle = getattr(node, "handle", None)
        return self.pl(name + ("_err" if handle == "STDERR" else ""), node, *args, typ="bool")

    def check_format(self, fmt: N) -> None:
        if fmt.kind in ("str", "interp"):
            text = fmt.value if fmt.kind == "str" else "".join(p for p in fmt.parts if isinstance(p, str))
            if "%v" in text or "%n" in text or "%a" in text or "%A" in text:
                self.refuse("UNSUPPORTED_CONSTRUCT", "Les formats %v, %n et %a ne sont pas pris en charge.", fmt)

    def builtin_sprintf(self, node: N, context: str) -> IRExpression:
        if not node.args:
            self.refuse("ARITY_MISMATCH", "sprintf attend un format.", node)
        self.check_format(node.args[0])
        return self.pl("sprintf", node, self.scalar(node.args[0]), *self.args(node.args[1:]), typ="str")

    def builtin_die(self, node: N, context: str) -> IRExpression:
        items = self.pl("list", node, *self.args(node.args), typ="list")
        return self.pl("die", node, items, *self.where(node), typ="any")

    def builtin_warn(self, node: N, context: str) -> IRExpression:
        items = self.pl("list", node, *self.args(node.args), typ="list")
        return self.pl("warn", node, items, *self.where(node), typ="bool")

    def builtin_length(self, node: N, context: str) -> IRExpression:
        self.arity(node, 0, 1)
        return self.pl("length", node, self.topic_or_arg(node), typ="any")

    def builtin_defined(self, node: N, context: str) -> IRExpression:
        self.arity(node, 0, 1)
        if node.args and node.args[0].kind == "var" and node.args[0].sigil == "@":
            self.refuse("UNSUPPORTED_CONSTRUCT", "defined @tableau n'est plus admis par Perl : testez @tableau.", node)
        if node.args and node.args[0].kind == "call" and node.args[0].name in self.subs and not node.args[0].parens:
            self.refuse("UNSUPPORTED_CONSTRUCT", "defined &sub n'est pas pris en charge.", node)
        return self.pl("is_defined", node, self.topic_or_arg(node), typ="bool")

    def builtin_undef(self, node: N, context: str) -> IRExpression:
        if node.args:
            self.refuse("UNSUPPORTED_CONSTRUCT", "undef $x n'est pris en charge que comme instruction.", node)
        return self.lit(node, None)

    def builtin_scalar(self, node: N, context: str) -> IRExpression:
        self.arity(node, 1, 1)
        arg = node.args[0]
        if arg.kind == "call" and arg.name == "reverse":
            return self.pl("reverse_str", node, *self.args(arg.args) if arg.args else [self.topic_or_arg(arg)], typ="str")
        if arg.kind == "call" and arg.name in ("grep", "map"):
            return self.pl("len", node, self.call(arg, "list"), typ="int")
        if self.is_list_expr(arg) and not (arg.kind == "var" and arg.sigil == "@"):
            self.refuse("CONTEXT_UNSUPPORTED", "scalar(…) d'une liste n'est pris en charge que pour un tableau, grep, map ou reverse.", node)
        return self.scalar(arg)

    def simple(self, node: N, op: str, typ: str, topic: bool = True) -> IRExpression:
        self.arity(node, 0 if topic else 1, 1)
        return self.pl(op, node, self.topic_or_arg(node), typ=typ)

    def builtin_lc(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "lc", "str")

    def builtin_uc(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "uc", "str")

    def builtin_lcfirst(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "lcfirst", "str")

    def builtin_ucfirst(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "ucfirst", "str")

    def builtin_chr(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "chr", "str")

    def builtin_ord(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "ord", "int")

    def builtin_int(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "int", "num")

    def builtin_abs(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "abs", "num")

    def builtin_hex(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "hex", "num")

    def builtin_oct(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "oct", "num")

    def builtin_quotemeta(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "quotemeta", "str")

    def builtin_exp(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "exp", "num")

    def builtin_sin(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "sin", "num")

    def builtin_cos(self, node: N, context: str) -> IRExpression:
        return self.simple(node, "cos", "num")

    def builtin_sqrt(self, node: N, context: str) -> IRExpression:
        self.arity(node, 0, 1)
        return self.pl("sqrt", node, self.topic_or_arg(node), *self.where(node), typ="num")

    def builtin_log(self, node: N, context: str) -> IRExpression:
        self.arity(node, 0, 1)
        return self.pl("log", node, self.topic_or_arg(node), *self.where(node), typ="num")

    def builtin_atan2(self, node: N, context: str) -> IRExpression:
        self.arity(node, 2, 2)
        return self.pl("atan2", node, self.scalar(node.args[0]), self.scalar(node.args[1]), typ="num")

    def builtin_substr(self, node: N, context: str) -> IRExpression:
        self.arity(node, 2, 3)
        return self.pl("substr", node, *[self.scalar(a) for a in node.args], typ="any")

    def builtin_index(self, node: N, context: str) -> IRExpression:
        self.arity(node, 2, 3)
        return self.pl("index", node, *[self.scalar(a) for a in node.args], typ="int")

    def builtin_rindex(self, node: N, context: str) -> IRExpression:
        self.arity(node, 2, 3)
        return self.pl("rindex", node, *[self.scalar(a) for a in node.args], typ="int")

    def builtin_join(self, node: N, context: str) -> IRExpression:
        self.arity(node, 1, None)
        return self.pl("join", node, self.scalar(node.args[0]), self.pl("list", node, *self.args(node.args[1:]), typ="list"), typ="str")

    def builtin_chomp(self, node: N, context: str) -> IRExpression:
        self.refuse("UNSUPPORTED_CONSTRUCT", "chomp n'est pris en charge que comme instruction : chomp($x);.", node)

    def builtin_exit(self, node: N, context: str) -> IRExpression:
        self.refuse("UNSUPPORTED_CONSTRUCT", "exit n'est pris en charge que comme instruction.", node)

    def array_arg(self, node: N, name: str) -> IRExpression:
        if not node.args or node.args[0].kind != "var" or node.args[0].sigil != "@":
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{name} attend un tableau : {name} @t….", node)
        if node.args[0].name == "_":
            self.refuse("ARGS_UNSUPPORTED", f"{name} @_ n'est pris en charge qu'en tête de sub.", node)
        return self.variable(node.args[0], "@")

    def builtin_push(self, node: N, context: str) -> IRExpression:
        array = self.array_arg(node, "push")
        return self.pl("push", node, array, *self.args(node.args[1:]), typ="int")

    def builtin_unshift(self, node: N, context: str) -> IRExpression:
        array = self.array_arg(node, "unshift")
        return self.pl("unshift", node, array, *self.args(node.args[1:]), typ="int")

    def builtin_pop(self, node: N, context: str) -> IRExpression:
        self.arity(node, 1, 1)
        return self.pl("pop", node, self.array_arg(node, "pop"))

    def builtin_shift(self, node: N, context: str) -> IRExpression:
        self.arity(node, 1, 1)
        return self.pl("shift", node, self.array_arg(node, "shift"))

    def builtin_splice(self, node: N, context: str) -> IRExpression:
        array = self.array_arg(node, "splice")
        if context == "scalar":
            self.refuse("CONTEXT_UNSUPPORTED", "splice en contexte scalaire n'est pas pris en charge.", node)
        rest = [self.scalar(a) for a in node.args[1:3]] + self.args(node.args[3:])
        return self.pl("splice", node, array, *rest, typ="list")

    def builtin_reverse(self, node: N, context: str) -> IRExpression:
        if context == "scalar":
            return self.pl("reverse_str", node, *(self.args(node.args) if node.args else [self.topic_or_arg(node)]), typ="str")
        return self.pl("reverse", node, self.pl("list", node, *self.args(node.args), typ="list"), typ="list")

    def builtin_sort(self, node: N, context: str) -> IRExpression:
        if context == "scalar":
            self.refuse("CONTEXT_UNSUPPORTED", "sort en contexte scalaire n'a pas de valeur définie en Perl.", node)
        items = self.pl("list", node, *self.args(node.args), typ="list")
        if node.block is None:
            return self.pl("sort", node, items, typ="list")
        return self.pl("sort", node, items, self.block_lambda(node.block, ["a", "b"]), typ="list")

    def builtin_map(self, node: N, context: str) -> IRExpression:
        if node.block is None:
            if not node.args:
                self.refuse("ARITY_MISMATCH", "map attend une expression et une liste.", node)
            block = N("blockfn", node, body=[N("expr", node.args[0], expr=node.args[0])])
            items_nodes = node.args[1:]
        else:
            block, items_nodes = node.block, node.args
        items = self.pl("list", node, *self.args(items_nodes), typ="list")
        expr = block.body[0].expr if len(block.body) == 1 and block.body[0].kind == "expr" else None
        if expr is not None and self.is_list_expr(expr):
            result = self.pl("map_list", node, self.block_list_lambda(block), items, typ="list")
        else:
            result = self.pl("map", node, self.block_lambda(block, ["_"]), items, typ="list")
        return self.pl("len", node, result, typ="int") if context == "scalar" else result

    def builtin_grep(self, node: N, context: str) -> IRExpression:
        if node.block is None:
            if not node.args:
                self.refuse("ARITY_MISMATCH", "grep attend une expression et une liste.", node)
            first = node.args[0]
            if first.kind == "match" and first.target is None:
                block = N("blockfn", node, body=[N("expr", first, expr=first)])
                return self.grep_match(node, first, node.args[1:], context)
            block = N("blockfn", node, body=[N("expr", first, expr=first)])
            items_nodes = node.args[1:]
        else:
            block, items_nodes = node.block, node.args
            body = block.body
            if len(body) == 1 and body[0].kind == "expr" and body[0].expr.kind == "match" and body[0].expr.target is None:
                return self.grep_match(node, body[0].expr, items_nodes, context)
            if len(body) == 1 and body[0].kind == "expr" and body[0].expr.kind == "unop" and body[0].expr.op == "!" \
                    and body[0].expr.operand.kind == "match" and body[0].expr.operand.target is None:
                return self.grep_match(node, body[0].expr.operand, items_nodes, context, negate=True)
        items = self.pl("list", node, *self.args(items_nodes), typ="list")
        result = self.pl("grep", node, self.block_lambda(block, ["_"]), items, typ="list")
        return self.pl("len", node, result, typ="int") if context == "scalar" else result

    def grep_match(self, node: N, match: N, items_nodes: list[N], context: str, negate: bool = False) -> IRExpression:
        """grep { /motif/ } @t (or { !/motif/ }): the pattern tested on each element (the captures are those of the grep, not kept)."""
        if "g" in match.flags:
            self.refuse("UNSUPPORTED_CONSTRUCT", "grep { /…/g } n'est pas pris en charge.", match)
        items = self.pl("list", node, *self.args(items_nodes), typ="list")
        regex = self.regex(match, match.pattern, match.flags, "")
        result = self.pl("grep_match", node, regex, items, self.lit(node, match.negate != negate), typ="list")
        return self.pl("len", node, result, typ="int") if context == "scalar" else result

    def builtin_split(self, node: N, context: str) -> IRExpression:
        self.arity(node, 1, 3)
        pattern_node = node.args[0]
        if pattern_node.kind == "match" and pattern_node.target is None:
            pattern = self.regex(pattern_node, pattern_node.pattern, pattern_node.flags, "")
        elif pattern_node.kind == "str" and pattern_node.value == " ":
            pattern = self.lit(node, None)
        elif pattern_node.kind in ("str", "interp") and (pattern_node.kind == "str" or all(isinstance(p, str) for p in pattern_node.parts)):
            text = pattern_node.value if pattern_node.kind == "str" else "".join(pattern_node.parts)
            pattern = self.lit(node, None) if text == " " else self.regex(pattern_node, text, "", "")
        else:
            self.refuse("UNSUPPORTED_CONSTRUCT", "split attend un motif littéral (/…/ ou ' ').", pattern_node)
        value = self.scalar(node.args[1]) if len(node.args) > 1 else self.topic_or_arg(N("call", node, name="split", args=[]))
        limit = [self.scalar(node.args[2])] if len(node.args) > 2 else []
        result = self.pl("split", node, pattern, value, *limit, typ="list")
        if context == "scalar":
            self.refuse("CONTEXT_UNSUPPORTED", "split en contexte scalaire n'est pas pris en charge : my @champs = split ….", node)
        return result


def _is_int_range(e: IRExpression) -> bool:
    return e.kind == "call" and e.operator == "pl" and e.raw == "range" and all(
        o.kind == "literal" and o.literal_type == "int" for o in e.operands[1:3])


def _is_shift(node: N) -> bool:
    return node.kind == "call" and node.name == "shift" and (not node.args or len(node.args) == 1 and node.args[0].kind == "var"
                                                              and node.args[0].sigil == "@" and node.args[0].name == "_")


def _words(node: N | None) -> list[str]:
    if node is None:
        return []
    if node.kind == "words":
        return list(node.words)
    if node.kind == "str":
        return [node.value]
    if node.kind == "list":
        return [w for item in node.items for w in _words(item)]
    return []


def _walk_statements(body: list[N]) -> list[N]:
    """Every statement of a body, those of nested blocks included."""
    out = []
    for stmt in body:
        out.append(stmt)
        if stmt.kind == "if":
            for _cond, inner in stmt.clauses:
                out.extend(_walk_statements(inner))
            if stmt.else_body:
                out.extend(_walk_statements(stmt.else_body))
        elif stmt.kind in ("while", "foreach", "cfor", "bare"):
            out.extend(_walk_statements(stmt.body))
    return out


def _walk_nodes(body: list[N]) -> list[N]:
    """Every node under these (statements or expressions), in order."""
    out: list[N] = []

    def visit(value: object) -> None:
        if isinstance(value, N):
            out.append(value)
            for key, item in value.__dict__.items():
                if key not in ("kind", "line", "col"):
                    visit(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                visit(item)

    visit(body)
    return out


def _last_value(body: list[N]) -> N | None:
    """The expression a sub returns implicitly (its last statement), when there is one."""
    if not body:
        return None
    last = body[-1]
    if last.kind == "expr":
        expr: N = last.expr
        return expr
    if last.kind == "if" and not last.modifier:
        for _cond, inner in last.clauses:
            value = _last_value(inner)
            if value is not None:
                return value
    return None


def lower_module(path: str, tree: list[N], comments: list[tuple[int, str]], modules: dict[str, ModuleInfo],
                 resolve: Callable[[str, list[str]], str | None]) -> tuple[IRModule, Lowerer]:
    lowerer = Lowerer(path, tree, comments, modules, resolve)
    module = lowerer.lower()
    return module, lowerer
