"""Syntax of the Java subset: tokens to a small tree, typed and checked later by `lower`.

A construction outside the subset stops the parse with the code that names it, so that a file is
never translated in part. Names are not resolved here (`a.b` may be a field, a class or a package).
"""

from __future__ import annotations

from typing import Any, NoReturn

from .lexer import Token

PRIMITIVES = frozenset({"boolean", "byte", "short", "int", "long", "char", "float", "double"})
_MODIFIERS = frozenset({"public", "private", "protected", "static", "final"})
_REFUSED_MODIFIERS = {
    "abstract": ("ABSTRACT_UNSUPPORTED", "Les classes et méthodes abstraites ne sont pas prises en charge."),
    "native": ("UNSUPPORTED_CONSTRUCT", "Les méthodes natives ne sont pas prises en charge."),
    "synchronized": ("THREADS_UNSUPPORTED", "synchronized (fils d'exécution) n'est pas pris en charge."),
    "volatile": ("THREADS_UNSUPPORTED", "volatile (fils d'exécution) n'est pas pris en charge."),
    "transient": ("UNSUPPORTED_CONSTRUCT", "transient (sérialisation) n'est pas pris en charge."),
    "strictfp": ("UNSUPPORTED_CONSTRUCT", "strictfp n'est pas pris en charge."),
    "default": ("INTERFACE_UNSUPPORTED", "Les méthodes par défaut d'interface ne sont pas prises en charge."),
    "sealed": ("INHERITANCE_UNSUPPORTED", "Les classes scellées ne sont pas prises en charge."),
}
_ASSIGN = frozenset({"=", "+=", "-=", "*=", "/=", "%=", "<<=", ">>=", ">>>=", "&=", "|=", "^="})
_BINARY = {
    "||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6, "<": 7, ">": 7, "<=": 7, ">=": 7,
    "<<": 8, ">>": 8, ">>>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10,
}
_LITERALS = frozenset({"int", "long", "float", "double", "char", "string"})


class ParseFailure(Exception):
    def __init__(self, code: str, message: str, line: int, col: int) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col = code, message, line, col


class N:
    """A node of the tree: `kind`, its position, and the fields of that kind."""

    def __init__(self, kind: str, at: Token | N, **fields: Any) -> None:
        self.kind = kind
        self.line: int = at.line
        self.col: int = at.col
        self.__dict__.update(fields)

    def __getattr__(self, name: str) -> Any:  # fields differ by kind
        raise AttributeError(name)

    def get(self, name: str, default: Any = None) -> Any:
        return self.__dict__.get(name, default)

    def __repr__(self) -> str:
        return f"N({self.kind}, {self.line})"


class TypeRef:
    """A written type: `name` (a primitive, `String`, a class or `List`), its arguments and its array depth."""

    def __init__(self, name: str, args: tuple[TypeRef, ...], dims: int, token: Token) -> None:
        self.name, self.args, self.dims, self.token = name, args, dims, token

    def __repr__(self) -> str:
        inner = f"<{', '.join(map(repr, self.args))}>" if self.args else ""
        return f"{self.name}{inner}{'[]' * self.dims}"


class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0

    # -- helpers -----------------------------------------------------------------------
    @property
    def tok(self) -> Token:
        return self.tokens[self.pos]

    def peek(self, offset: int = 1) -> Token:
        return self.tokens[min(self.pos + offset, len(self.tokens) - 1)]

    def advance(self) -> Token:
        token = self.tokens[self.pos]
        if token.kind != "eof":
            self.pos += 1
        return token

    def at(self, value: str, offset: int = 0) -> bool:
        token = self.peek(offset) if offset else self.tok
        return token.value == value and token.kind in ("op", "keyword", "ident")

    def accept(self, value: str) -> bool:
        if self.at(value):
            self.advance()
            return True
        return False

    def expect(self, value: str) -> Token:
        if not self.at(value):
            found = self.tok.value or "fin du fichier"
            self.fail("PARSE_ERROR", f"'{value}' attendu, trouvé '{found}'.")
        return self.advance()

    def fail(self, code: str, message: str, at: Token | N | None = None) -> NoReturn:
        where = at or self.tok
        raise ParseFailure(code, message, where.line, where.col)

    def ident(self) -> Token:
        if self.tok.kind != "ident":
            if self.tok.kind == "keyword":
                self.fail("PARSE_ERROR", f"Nom attendu, trouvé le mot-clé '{self.tok.value}'.")
            self.fail("PARSE_ERROR", f"Nom attendu, trouvé '{self.tok.value or 'fin du fichier'}'.")
        return self.advance()

    def qualified(self) -> tuple[str, Token]:
        first = self.ident()
        parts = [first.value]
        while self.at(".") and self.peek().kind == "ident":
            self.advance()
            parts.append(self.advance().value)
        return ".".join(parts), first

    def shift_op(self) -> str | None:
        """`>>` and `>>>` written as joined `>` tokens (the lexer leaves them apart for generics)."""
        if self.at("<<"):
            return "<<"
        if self.at(">") and self.peek().value == ">" and self.peek().joined:
            if self.peek(2).value == ">" and self.peek(2).joined:
                return ">>>"
            return ">>"
        return None

    # -- annotations and modifiers -------------------------------------------------------
    def annotation(self) -> str:
        at = self.expect("@")
        if self.at("interface"):
            self.fail("ANNOTATION_UNSUPPORTED", "Les déclarations d'annotations ne sont pas prises en charge.", at)
        name, _ = self.qualified()
        if name not in ("Override", "SuppressWarnings", "java.lang.Override", "java.lang.SuppressWarnings"):
            self.fail("ANNOTATION_UNSUPPORTED", f"L'annotation @{name} n'est pas prise en charge (seules @Override et "
                      "@SuppressWarnings le sont).", at)
        if self.accept("("):
            depth = 1
            while depth and self.tok.kind != "eof":
                depth += self.at("(") - self.at(")")
                self.advance()
        return name.rsplit(".", 1)[-1]

    def modifiers(self) -> tuple[set[str], set[str], Token]:
        first = self.tok
        found: set[str] = set()
        notes: set[str] = set()
        while True:
            if self.at("@"):
                notes.add(self.annotation())
                continue
            word = self.tok.value
            refused = self.tok.kind == "keyword" and word in _REFUSED_MODIFIERS or \
                self.tok.kind == "ident" and word == "sealed" and self.peek().value in ("class", "interface", "abstract", "public")
            if refused:
                code, message = _REFUSED_MODIFIERS[word]
                self.fail(code, message)
            if self.tok.kind == "keyword" and word in _MODIFIERS:
                if word in found:
                    self.fail("PARSE_ERROR", f"Modificateur '{word}' répété.")
                found.add(word)
                self.advance()
                continue
            break
        return found, notes, first

    # -- types -------------------------------------------------------------------------
    def starts_type(self) -> bool:
        token = self.tok
        return token.kind == "keyword" and token.value in PRIMITIVES or token.kind == "ident"

    def type_ref(self, allow_diamond: bool = False) -> TypeRef:
        token = self.tok
        if token.kind == "keyword" and token.value in PRIMITIVES:
            self.advance()
            name = token.value
            args: tuple[TypeRef, ...] = ()
        elif token.kind == "keyword" and token.value == "void":
            self.fail("PARSE_ERROR", "void n'est pas un type de variable.")
        else:
            name, token = self.qualified()
            args = self.type_args(allow_diamond)
            if self.at(".") and self.peek().kind == "ident":
                self.fail("NESTED_CLASS_UNSUPPORTED", "Les types imbriqués (A<B>.C) ne sont pas pris en charge.")
        dims = 0
        while self.at("[") and self.at("]", 1):
            self.advance()
            self.advance()
            dims += 1
        if self.at("..."):
            self.fail("VARARGS_UNSUPPORTED", "Les paramètres variadiques (...) ne sont pas pris en charge.")
        return TypeRef(name, args, dims, token)

    def type_args(self, allow_diamond: bool = False) -> tuple[TypeRef, ...]:
        if not self.at("<"):
            return ()
        start = self.advance()
        if self.at(">"):
            if not allow_diamond:
                self.fail("PARSE_ERROR", "Arguments de type attendus.", start)
            self.advance()
            return (TypeRef("<>", (), 0, start),)
        args = []
        while True:
            if self.at("?"):
                self.fail("GENERICS_UNSUPPORTED", "Les jokers de type (?) ne sont pas pris en charge.")
            if self.tok.kind == "keyword" and self.tok.value in PRIMITIVES:
                self.fail("PARSE_ERROR", f"Un argument de type ne peut pas être primitif ({self.tok.value}).")
            args.append(self.type_ref())
            if not self.accept(","):
                break
        self.expect(">")
        return tuple(args)

    # -- compilation unit ------------------------------------------------------------------
    def unit(self) -> N:
        first = self.tok
        package = None
        if self.at("@"):
            self.fail("ANNOTATION_UNSUPPORTED", "Les annotations de paquet ne sont pas prises en charge.")
        if self.at("package"):
            at = self.advance()
            name, _ = self.qualified()
            self.expect(";")
            package = N("package", at, name=name)
        imports = []
        while self.at("import"):
            at = self.advance()
            static = self.accept("static")
            name, _ = self.qualified()
            star = False
            if self.at(".") and self.at("*", 1):
                self.advance()
                self.advance()
                star = True
            self.expect(";")
            imports.append(N("import", at, name=name, static=static, star=star))
        types = []
        while self.tok.kind != "eof":
            if self.accept(";"):
                continue
            types.append(self.type_declaration())
        return N("unit", first, package=package, imports=imports, types=types)

    def type_declaration(self) -> N:
        mods, notes, first = self.modifiers()
        token = self.tok
        if token.value == "interface" or token.value == "@":
            self.fail("INTERFACE_UNSUPPORTED", "Les interfaces ne sont pas prises en charge.")
        if token.value == "enum":
            self.fail("ENUM_UNSUPPORTED", "Les énumérations (enum) ne sont pas prises en charge.")
        if token.kind == "ident" and token.value == "record":
            self.fail("RECORD_UNSUPPORTED", "Les records ne sont pas pris en charge.")
        if not self.at("class"):
            self.fail("PARSE_ERROR", f"Déclaration de classe attendue, trouvé '{token.value or 'fin du fichier'}'.")
        self.advance()
        name = self.ident()
        if self.at("<"):
            self.fail("GENERICS_UNSUPPORTED", "Les classes génériques ne sont pas prises en charge.")
        extends = None
        if self.accept("extends"):
            extends = self.type_ref()
        if self.at("implements"):
            self.fail("INTERFACE_UNSUPPORTED", "implements (interfaces) n'est pas pris en charge.")
        if self.tok.kind == "ident" and self.tok.value == "permits":
            self.fail("INHERITANCE_UNSUPPORTED", "Les classes scellées ne sont pas prises en charge.")
        members = self.class_body(name.value)
        if "static" in mods:
            self.fail("PARSE_ERROR", "Une classe de premier niveau ne peut pas être static.", first)
        return N("class", name, name=name.value, mods=mods, extends=extends, members=members)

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
        if self.at("{") or self.at("static") and self.at("{", 1):
            self.fail("INITIALIZER_UNSUPPORTED", "Les blocs d'initialisation ({ } ou static { }) ne sont pas pris en charge.")
        mods, notes, first = self.modifiers()
        token = self.tok
        if token.value in ("class", "interface", "enum") or token.kind == "ident" and token.value == "record" and self.peek().kind == "ident":
            self.fail("NESTED_CLASS_UNSUPPORTED", "Les types imbriqués dans une classe ne sont pas pris en charge.")
        if self.at("<"):
            self.fail("GENERICS_UNSUPPORTED", "Les méthodes génériques ne sont pas prises en charge.")
        if token.kind == "ident" and token.value == class_name and self.at("(", 1):
            self.advance()
            params = self.parameters()
            self.throws()
            body = self.block()
            return [N("constructor", token, mods=mods, params=params, body=body)]
        if self.at("void"):
            self.advance()
            ret = None
        else:
            if not self.starts_type():
                self.fail("PARSE_ERROR", f"Membre de classe attendu, trouvé '{token.value or 'fin du fichier'}'.")
            ret = self.type_ref()
        name = self.ident()
        if self.at("("):
            params = self.parameters()
            if self.at("["):
                self.fail("PARSE_ERROR", "Crochets après les paramètres non pris en charge.")
            self.throws()
            if self.at(";"):
                self.fail("ABSTRACT_UNSUPPORTED", "Méthode sans corps : les méthodes abstraites ne sont pas prises en charge.")
            body = self.block()
            return [N("method", name, name=name.value, mods=mods, notes=notes, ret=ret, params=params, body=body)]
        if ret is None:
            self.fail("PARSE_ERROR", "Un champ ne peut pas être de type void.", name)
        fields = []
        while True:
            if self.at("["):
                self.fail("PARSE_ERROR", "Les crochets après le nom (int a[]) ne sont pas pris en charge : écrire int[] a.")
            init = None
            if self.accept("="):
                init = self.var_initializer()
            fields.append(N("field", name, name=name.value, mods=mods, type=ret, init=init))
            if not self.accept(","):
                break
            name = self.ident()
        self.expect(";")
        return fields

    def throws(self) -> None:
        if self.accept("throws"):
            self.qualified()
            while self.accept(","):
                self.qualified()

    def parameters(self) -> list[N]:
        self.expect("(")
        params: list[N] = []
        if self.accept(")"):
            return params
        while True:
            mods, _, _ = self.modifiers()
            if mods - {"final"}:
                self.fail("PARSE_ERROR", "Seul final est admis devant un paramètre.")
            ptype = self.type_ref()
            name = self.ident()
            if self.at("["):
                self.fail("PARSE_ERROR", "Les crochets après le nom (int a[]) ne sont pas pris en charge : écrire int[] a.")
            params.append(N("param", name, name=name.value, type=ptype, final="final" in mods))
            if not self.accept(","):
                break
        self.expect(")")
        return params

    # -- statements ---------------------------------------------------------------------
    def block(self) -> N:
        start = self.expect("{")
        items: list[N] = []
        while not self.at("}"):
            if self.tok.kind == "eof":
                self.fail("PARSE_ERROR", "'}' attendu.")
            items.extend(self.block_statement())
        self.expect("}")
        return N("block", start, items=items)

    def is_declaration(self) -> bool:
        """A local declaration: `Type name`, with Type possibly generic or an array."""
        token = self.tok
        if token.kind == "keyword" and token.value in PRIMITIVES:
            return True
        if token.kind == "keyword" and token.value == "final" or token.value == "@":
            return True
        if token.kind != "ident":
            return False
        if token.value == "var" and self.peek().kind == "ident":
            return True
        saved = self.pos
        try:
            self.type_ref()
            return self.tok.kind == "ident"
        except ParseFailure:
            return False
        finally:
            self.pos = saved

    def block_statement(self) -> list[N]:
        if self.at("class") or self.at("interface") or self.at("enum") or (self.at("abstract") or self.at("static")) \
                and self.at("class", 1):
            self.fail("NESTED_CLASS_UNSUPPORTED", "Les classes locales ne sont pas prises en charge.")
        if self.tok.kind == "ident" and self.tok.value == "record" and self.peek().kind == "ident" and self.at("(", 2):
            self.fail("RECORD_UNSUPPORTED", "Les records ne sont pas pris en charge.")
        if self.tok.kind == "ident" and self.tok.value == "yield" and self.peek().kind in ("ident", "int", "string") \
                and not self.at("=", 1):  # `yield x + 1;` is a statement, not the declaration of x of type yield
            return [self.statement()]
        if self.is_declaration():
            decls = self.local_declaration()
            self.expect(";")
            return decls
        return [self.statement()]

    def local_declaration(self) -> list[N]:
        mods, _, first = self.modifiers()
        if mods - {"final"}:
            self.fail("PARSE_ERROR", "Seul final est admis devant une variable locale.", first)
        if self.tok.kind == "ident" and self.tok.value == "var" and self.peek().kind == "ident":
            token = self.advance()
            vtype: TypeRef | None = TypeRef("var", (), 0, token)
        else:
            vtype = self.type_ref()
        decls = []
        while True:
            name = self.ident()
            if self.at("["):
                self.fail("PARSE_ERROR", "Les crochets après le nom (int a[]) ne sont pas pris en charge : écrire int[] a.")
            init = None
            if self.accept("="):
                init = self.var_initializer()
            decls.append(N("local", name, name=name.value, type=vtype, init=init, final="final" in mods))
            if not self.accept(","):
                break
        return decls

    def var_initializer(self) -> N:
        if self.at("{"):
            return self.array_initializer()
        return self.expression()

    def array_initializer(self) -> N:
        start = self.expect("{")
        items = []
        while not self.at("}"):
            items.append(self.var_initializer())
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
            self.advance()
            self.advance()
            inner = self.statement()
            if inner.kind not in ("for", "foreach", "while", "do"):
                self.fail("LABEL_UNSUPPORTED", "Une étiquette ne peut précéder qu'une boucle.", token)
            return N("labeled", token, label=token.value, body=inner)
        if value == "if":
            self.advance()
            self.expect("(")
            test = self.expression()
            self.expect(")")
            then = self.statement()
            other = self.statement() if self.accept("else") else None
            return N("if", token, test=test, then=then, other=other)
        if value == "while":
            self.advance()
            self.expect("(")
            test = self.expression()
            self.expect(")")
            return N("while", token, test=test, body=self.statement())
        if value == "do":
            self.advance()
            body = self.statement()
            self.expect("while")
            self.expect("(")
            test = self.expression()
            self.expect(")")
            self.expect(";")
            return N("do", token, test=test, body=body)
        if value == "for":
            return self.for_statement()
        if value == "switch":
            node = self.switch(token, expression=False)
            return node
        if value == "return":
            self.advance()
            result = None if self.at(";") else self.expression()
            self.expect(";")
            return N("return", token, value=result)
        if value in ("break", "continue"):
            self.advance()
            label = self.ident().value if self.tok.kind == "ident" else None
            self.expect(";")
            return N(value, token, label=label)
        if value == "throw":
            self.advance()
            thrown = self.expression()
            self.expect(";")
            return N("throw", token, value=thrown)
        if value == "try":
            return self.try_statement()
        if value == "assert":
            self.fail("ASSERT_UNSUPPORTED", "assert n'est pas pris en charge (désactivé par défaut en Java, activé "
                      "autrement en Kotlin).")
        if token.kind == "ident" and token.value == "yield" and not self.at("=", 1) and not self.at("(", 1):
            self.advance()
            result = self.expression()
            self.expect(";")
            return N("yield", token, value=result)
        if value in ("synchronized",):
            self.fail("THREADS_UNSUPPORTED", "synchronized (fils d'exécution) n'est pas pris en charge.")
        if value in ("else", "case", "default", "catch", "finally"):
            self.fail("PARSE_ERROR", f"'{value}' inattendu.")
        expr = self.expression()
        self.expect(";")
        return N("expr", token, expr=expr)

    def for_statement(self) -> N:
        token = self.advance()
        self.expect("(")
        if self.is_declaration():
            saved = self.pos
            mods, _, _ = self.modifiers()
            if self.tok.kind == "ident" and self.tok.value == "var" and self.peek().kind == "ident":
                vtoken = self.advance()
                vtype = TypeRef("var", (), 0, vtoken)
            else:
                vtype = self.type_ref()
            name = self.ident()
            if self.accept(":"):
                iterable = self.expression()
                self.expect(")")
                return N("foreach", token, name=name.value, type=vtype, iterable=iterable, final="final" in mods,
                         body=self.statement())
            self.pos = saved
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
        return N("for", token, init=init, test=test, update=update, body=self.statement())

    def try_statement(self) -> N:
        token = self.advance()
        if self.at("("):
            self.fail("TRY_RESOURCES_UNSUPPORTED", "try avec ressources (try (...)) n'est pas pris en charge.")
        body = self.block()
        catches = []
        while self.at("catch"):
            at = self.advance()
            self.expect("(")
            mods, _, _ = self.modifiers()
            types = [self.type_ref()]
            while self.accept("|"):
                types.append(self.type_ref())
            name = self.ident()
            self.expect(")")
            catches.append(N("catch", at, types=types, name=name.value, body=self.block()))
        final = self.block() if self.accept("finally") else None
        if not catches and final is None:
            self.fail("PARSE_ERROR", "try sans catch ni finally.", token)
        return N("try", token, body=body, catches=catches, final=final)

    def switch(self, token: Token, expression: bool) -> N:
        self.advance()
        self.expect("(")
        subject = self.expression()
        self.expect(")")
        self.expect("{")
        cases: list[N] = []
        arrow: bool | None = None
        while not self.at("}"):
            at = self.tok
            labels: list[N] | None
            if self.accept("default"):
                labels = None
            elif self.accept("case"):
                labels = []
                while True:
                    if self.at("null"):
                        self.fail("NULL_UNSUPPORTED", "case null n'est pas pris en charge.")
                    if self.starts_type() and self.peek().kind == "ident":
                        self.fail("PATTERN_UNSUPPORTED", "Les motifs dans un case (case Type t) ne sont pas pris en charge.")
                    labels.append(self.conditional())
                    if self.at("default"):
                        self.fail("PARSE_ERROR", "case ..., default n'est pas pris en charge.")
                    if not self.accept(","):
                        break
                if self.tok.kind == "ident" and self.tok.value == "when":
                    self.fail("PATTERN_UNSUPPORTED", "Les gardes (when) dans un case ne sont pas pris en charge.")
            else:
                self.fail("PARSE_ERROR", f"case ou default attendu, trouvé '{self.tok.value}'.")
            if self.at("->"):
                if arrow is False:
                    self.fail("PARSE_ERROR", "case : et case -> mélangés dans un même switch.")
                arrow = True
                self.advance()
                if self.at("{"):
                    body: list[N] = [self.block()]
                    kind = "block"
                elif self.at("throw"):
                    body = [self.statement()]
                    kind = "throw"
                else:
                    start = self.tok
                    value = self.expression()
                    self.expect(";")
                    body = [N("expr", start, expr=value)]
                    kind = "expr"
                cases.append(N("case", at, labels=labels, body=body, arrow=kind))
            else:
                self.expect(":")
                if arrow is True:
                    self.fail("PARSE_ERROR", "case : et case -> mélangés dans un même switch.")
                arrow = False
                body = []
                while not (self.at("case") or self.at("default") and (self.at(":", 1) or self.at("->", 1)) or self.at("}")):
                    if self.tok.kind == "eof":
                        self.fail("PARSE_ERROR", "'}' attendu à la fin du switch.")
                    body.extend(self.block_statement())
                cases.append(N("case", at, labels=labels, body=body, arrow=None))
        self.expect("}")
        return N("switch", token, subject=subject, cases=cases, arrow=bool(arrow), expression=expression)

    # -- expressions ------------------------------------------------------------------------
    def expression(self) -> N:
        return self.assignment()

    def assignment(self) -> N:
        if self.tok.kind == "ident" and self.at("->", 1) or self.at("(") and self.lambda_ahead():
            self.fail("LAMBDA_UNSUPPORTED", "Les expressions lambda ne sont pas prises en charge.")
        left = self.conditional()
        if self.tok.kind == "op" and self.tok.value in _ASSIGN:
            op = self.advance()
            right = self.assignment() if not self.at("{") else self.fail(
                "PARSE_ERROR", "Un initialiseur { ... } n'est admis que dans une déclaration.")
            return N("assign", op, op=op.value, target=left, value=right)
        return left

    def lambda_ahead(self) -> bool:
        """`(a, b) ->` or `() ->` or `(int a) ->`: a lambda."""
        depth, i = 0, self.pos
        while i < len(self.tokens):
            token = self.tokens[i]
            if token.value == "(" and token.kind == "op":
                depth += 1
            elif token.value == ")" and token.kind == "op":
                depth -= 1
                if depth == 0:
                    after = self.tokens[i + 1] if i + 1 < len(self.tokens) else token
                    return after.value == "->" and after.kind == "op"
            elif token.kind == "eof" or token.value in (";", "{", "}") and token.kind == "op":
                return False
            i += 1
        return False

    def conditional(self) -> N:
        test = self.binary(1)
        if self.at("?"):
            at = self.advance()
            then = self.expression()
            self.expect(":")
            if self.tok.kind == "ident" and self.at("->", 1) or self.at("(") and self.lambda_ahead():
                self.fail("LAMBDA_UNSUPPORTED", "Les expressions lambda ne sont pas prises en charge.")
            other = self.conditional()
            return N("ternary", at, test=test, then=then, other=other)
        return test

    def binary(self, level: int) -> N:
        left = self.unary()
        return self.binary_rest(left, level)

    def binary_rest(self, left: N, level: int) -> N:
        while True:
            op = self.shift_op()
            width = 1
            if op is not None:
                width = 1 if op == "<<" else len(op)
            elif self.tok.kind == "op" and self.tok.value in _BINARY:
                op = self.tok.value
            elif self.at("instanceof"):
                if level > 7:
                    return left
                self.fail("INSTANCEOF_UNSUPPORTED", "instanceof n'est pas pris en charge.")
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

    def cast_ahead(self) -> bool:
        """`(Type) expr`: a cast. A primitive type in parentheses always is; a reference type is when followed by
        something that cannot continue an expression in parentheses."""
        if not self.at("("):
            return False
        nxt = self.peek()
        if nxt.kind == "keyword" and nxt.value in PRIMITIVES:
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
            return token.kind in ("ident", "string", "char", "int", "long", "float", "double") or \
                token.kind == "keyword" and token.value in ("this", "new", "true", "false", "null", "super", "switch") or \
                token.kind == "op" and token.value in ("(", "!", "~")
        except ParseFailure:
            return False
        finally:
            self.pos = saved

    def unary(self) -> N:
        token = self.tok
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
            if self.tok.kind == "ident" and self.at("->", 1) or self.at("(") and self.lambda_ahead():
                self.fail("LAMBDA_UNSUPPORTED", "Les expressions lambda ne sont pas prises en charge.")
            return N("cast", token, type=ctype, operand=self.unary())
        return self.postfix()

    def arguments(self) -> list[N]:
        self.expect("(")
        args: list[N] = []
        if self.accept(")"):
            return args
        while True:
            args.append(self.expression())
            if not self.accept(","):
                break
        self.expect(")")
        return args

    def postfix(self) -> N:
        node = self.primary()
        while True:
            token = self.tok
            if self.at("."):
                self.advance()
                if self.at("<"):
                    self.fail("GENERICS_UNSUPPORTED", "Les arguments de type explicites (x.<T>f()) ne sont pas pris en charge.")
                if self.at("new"):
                    self.fail("NESTED_CLASS_UNSUPPORTED", "Les classes internes (x.new C()) ne sont pas prises en charge.")
                if self.at("class"):
                    self.fail("REFLECTION_UNSUPPORTED", "Les littéraux de classe (X.class) ne sont pas pris en charge.")
                if self.at("this"):
                    self.fail("NESTED_CLASS_UNSUPPORTED", "X.this (classes internes) n'est pas pris en charge.")
                name = self.ident()
                if self.at("("):
                    node = N("call", name, target=node, name=name.value, args=self.arguments())
                else:
                    node = N("field", name, target=node, name=name.value)
                continue
            if self.at("::"):
                self.fail("LAMBDA_UNSUPPORTED", "Les références de méthode (::) ne sont pas prises en charge.")
            if self.at("["):
                self.advance()
                index = self.expression()
                self.expect("]")
                node = N("index", token, target=node, index=index)
                continue
            if token.kind == "op" and token.value in ("++", "--"):
                self.advance()
                node = N("postfix", token, op=token.value, operand=node)
                continue
            return node

    def primary(self) -> N:
        token = self.tok
        kind = token.kind
        if kind in _LITERALS:
            self.advance()
            return N("literal", token, type=kind, value=token.value)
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
                    return N("this_call", token, args=self.arguments())
                return N("this", token)
            if value == "super":
                self.advance()
                if self.at("("):
                    return N("super_call", token, args=self.arguments())
                self.fail("INHERITANCE_UNSUPPORTED", "super (héritage) n'est pas pris en charge.", token)
            if value == "new":
                return self.creator()
            if value == "switch":
                return self.switch(token, expression=True)
            if value in PRIMITIVES or value == "void":
                if self.at(".", 1) and self.at("class", 2):
                    self.fail("REFLECTION_UNSUPPORTED", "Les littéraux de classe (int.class) ne sont pas pris en charge.")
                self.fail("PARSE_ERROR", f"Expression attendue, trouvé le type '{value}'.")
            self.fail("PARSE_ERROR", f"Expression attendue, trouvé le mot-clé '{value}'.")
        if kind == "ident":
            self.advance()
            if self.at("("):
                return N("call", token, target=None, name=token.value, args=self.arguments())
            return N("name", token, name=token.value)
        if self.at("("):
            self.advance()
            inner = self.expression()
            self.expect(")")
            return N("paren", token, inner=inner)
        self.fail("PARSE_ERROR", f"Expression attendue, trouvé '{token.value or 'fin du fichier'}'.")

    def creator(self) -> N:
        token = self.advance()  # new
        if self.tok.kind == "keyword" and self.tok.value in PRIMITIVES:
            first = self.advance()
            base = TypeRef(first.value, (), 0, first)
        else:
            name, first = self.qualified()
            base = TypeRef(name, self.type_args(allow_diamond=True), 0, first)
        if self.at("["):
            dims: list[N | None] = []
            while self.at("["):
                self.advance()
                if self.at("]"):
                    self.advance()
                    dims.append(None)
                else:
                    dims.append(self.expression())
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
            return N("new_array", token, type=atype, dims=dims)
        if base.name in PRIMITIVES:
            self.fail("PARSE_ERROR", "Un type primitif ne s'instancie pas avec new.", token)
        args = self.arguments()
        if self.at("{"):
            self.fail("ANONYMOUS_CLASS_UNSUPPORTED", "Les classes anonymes ne sont pas prises en charge.")
        return N("new", token, type=base, args=args)


def parse(tokens: list[Token]) -> N:
    return Parser(tokens).unit()
