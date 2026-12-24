"""Syntax of the PHP subset: tokens to a small tree, checked and typed later by `lower`.

Every construction outside the subset stops the parse with the code that names it, so a file is never
translated in part. Keywords and the names of functions are case-insensitive, as in PHP.
"""

from __future__ import annotations

from typing import Any, NoReturn

from .lexer import LexError, Token, tokenize

ASSIGN_OPS = frozenset({"=", "+=", "-=", "*=", "/=", ".=", "%=", "**=", "??=", "&=", "|=", "^=", "<<=", ">>="})
# Binary operators, lowest precedence first (PHP 8): `??` is right-associative, comparisons are not associative.
_LEVELS: list[tuple[str, ...]] = [
    ("??",), ("||",), ("&&",), ("|",), ("^",), ("&",), ("==", "!=", "===", "!==", "<>", "<=>"), ("<", "<=", ">", ">="),
    (".",), ("<<", ">>"), ("+", "-"), ("*", "/", "%"),
]
_KEYWORD_LEVELS = {"or": 0, "xor": 1, "and": 2}
_REFUSED_WORDS = {
    "global": ("GLOBAL_UNSUPPORTED", "global n'est pas pris en charge : passez la valeur en paramètre."),
    "static": ("STATIC_UNSUPPORTED", "Les variables static ne sont pas prises en charge."),
    "namespace": ("NAMESPACE_UNSUPPORTED", "Les espaces de noms (namespace) ne sont pas pris en charge."),
    "use": ("NAMESPACE_UNSUPPORTED", "use (espaces de noms) n'est pas pris en charge."),
    "interface": ("CLASS_UNSUPPORTED", "Les interfaces ne sont pas prises en charge."),
    "trait": ("CLASS_UNSUPPORTED", "Les traits ne sont pas pris en charge."),
    "enum": ("CLASS_UNSUPPORTED", "Les énumérations (enum) ne sont pas prises en charge."),
    "abstract": ("CLASS_UNSUPPORTED", "Les classes abstraites ne sont pas prises en charge."),
    "final": ("CLASS_UNSUPPORTED", "Les classes final ne sont pas prises en charge."),
    "readonly": ("CLASS_UNSUPPORTED", "Les classes readonly ne sont pas prises en charge."),
    "goto": ("UNSUPPORTED_CONSTRUCT", "goto n'est pas pris en charge."),
    "eval": ("UNSUPPORTED_CONSTRUCT", "eval n'est pas pris en charge."),
    "yield": ("GENERATOR_UNSUPPORTED", "Les générateurs (yield) ne sont pas pris en charge."),
    "clone": ("OBJECT_UNSUPPORTED", "clone (objets) n'est pas pris en charge."),
    "declare": ("UNSUPPORTED_CONSTRUCT", "Seul declare(strict_types=1); en tête de fichier est pris en charge."),
    "endif": ("UNSUPPORTED_CONSTRUCT", "La syntaxe alternative (if: … endif;) n'est pas prise en charge."),
    "endwhile": ("UNSUPPORTED_CONSTRUCT", "La syntaxe alternative (while: … endwhile;) n'est pas prise en charge."),
    "endfor": ("UNSUPPORTED_CONSTRUCT", "La syntaxe alternative (for: … endfor;) n'est pas prise en charge."),
    "endforeach": ("UNSUPPORTED_CONSTRUCT", "La syntaxe alternative (foreach: … endforeach;) n'est pas prise en charge."),
    "endswitch": ("UNSUPPORTED_CONSTRUCT", "La syntaxe alternative (switch: … endswitch;) n'est pas prise en charge."),
    "include": ("INCLUDE_UNSUPPORTED", "include n'est pas pris en charge : utilisez require_once."),
    "include_once": ("INCLUDE_UNSUPPORTED", "include_once n'est pas pris en charge : utilisez require_once."),
    "list": ("UNSUPPORTED_CONSTRUCT", "list(...) n'est pris en charge qu'à gauche d'une affectation."),
    "__halt_compiler": ("UNSUPPORTED_CONSTRUCT", "__halt_compiler n'est pas pris en charge."),
}
_STATEMENTS = frozenset({"echo", "if", "while", "do", "for", "foreach", "switch", "break", "continue", "return", "try", "unset"})
_TYPE_WORDS = {"int", "float", "string", "bool", "array", "mixed", "void", "null", "callable", "iterable", "never", "false", "true",
               "object", "self", "static", "parent"}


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

    def __repr__(self) -> str:
        return f"N({self.kind}, {self.line})"


class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0
        self.function_depth = 0

    # -- tokens ---------------------------------------------------------------------------------
    @property
    def tok(self) -> Token:
        return self.tokens[self.pos]

    def ahead(self, offset: int = 1) -> Token:
        return self.tokens[min(self.pos + offset, len(self.tokens) - 1)]

    def next(self) -> Token:
        token = self.tok
        self.pos = min(self.pos + 1, len(self.tokens) - 1)
        return token

    def fail(self, code: str, message: str, at: Token | N | None = None) -> NoReturn:
        at = at or self.tok
        raise ParseFailure(code, message, at.line, at.col)

    def is_op(self, value: str, offset: int = 0) -> bool:
        token = self.ahead(offset) if offset else self.tok
        return token.kind == "op" and token.value == value

    def is_word(self, *words: str, offset: int = 0) -> bool:
        token = self.ahead(offset) if offset else self.tok
        return token.kind == "ident" and token.value.lower() in words

    def accept(self, value: str) -> bool:
        if self.is_op(value):
            self.next()
            return True
        return False

    def expect(self, value: str, what: str | None = None) -> Token:
        if not self.is_op(value):
            found = self.tok.value or "fin du fichier"
            self.fail("SYNTAX_ERROR", f"« {value} » attendu{' ' + what if what else ''}, trouvé « {found} ».")
        return self.next()

    def expect_word(self, word: str) -> Token:
        if not self.is_word(word):
            self.fail("SYNTAX_ERROR", f"« {word} » attendu, trouvé « {self.tok.value or 'fin du fichier'} ».")
        return self.next()

    def name(self) -> Token:
        if self.tok.kind != "ident":
            self.fail("SYNTAX_ERROR", f"Nom attendu, trouvé « {self.tok.value or 'fin du fichier'} ».")
        return self.next()

    # -- statements -----------------------------------------------------------------------------
    def program(self) -> list[N]:
        body: list[N] = []
        first = True
        while self.tok.kind != "eof":
            if self.is_word("declare"):
                at = self.next()
                if not first:
                    self.fail("UNSUPPORTED_CONSTRUCT", "declare(strict_types=1) doit être la première instruction du fichier.", at)
                self.expect("(")
                word = self.name()
                self.expect("=")
                value = self.next()
                self.expect(")")
                self.expect(";")
                if word.value.lower() != "strict_types" or value.kind != "int" or value.value not in ("0", "1"):
                    self.fail("UNSUPPORTED_CONSTRUCT", "Seul declare(strict_types=0|1) est pris en charge.", at)
                body.append(N("declare", at, strict=value.value == "1"))
                first = False
                continue
            first = False
            if self.accept(";"):
                continue
            body.append(self.statement(top=True))
        return body

    def block(self) -> list[N]:
        """A statement or a { … } block: the list of its statements."""
        if self.is_op("{"):
            self.next()
            body = []
            while not self.is_op("}"):
                if self.tok.kind == "eof":
                    self.fail("SYNTAX_ERROR", "« } » attendu avant la fin du fichier.")
                if self.accept(";"):
                    continue
                body.append(self.statement())
            self.next()
            return body
        if self.is_op(":"):
            self.fail("UNSUPPORTED_CONSTRUCT", "La syntaxe alternative (: … end…;) n'est pas prise en charge.")
        if self.accept(";"):
            return []
        return [self.statement()]

    def statement(self, top: bool = False) -> N:
        tok = self.tok
        if tok.kind == "op" and tok.value == "{":
            return N("block", tok, body=self.block())
        if tok.kind == "ident":
            word = tok.value.lower()
            if word in _REFUSED_WORDS and not (word == "static" and (self.is_op("::", 1) or self.is_word("function", "fn", offset=1))) \
                    and not (word == "list" and self.is_op("(", 1)):
                code, message = _REFUSED_WORDS[word]
                self.fail(code, message)
            if word == "function" and self.ahead().kind == "ident" or word == "function" and self.is_op("&", 1):
                if not top:
                    self.fail("NESTED_FUNCTION", "Une fonction déclarée dans un bloc ou une fonction n'est pas prise en charge.")
                return self.function()
            if word == "class":
                return self.class_declaration(top)
            if word in _STATEMENTS:
                return getattr(self, f"st_{word}")()  # type: ignore[no-any-return]
            if word == "const":
                return self.st_const(top)
        expr = self.expression()
        self.end_statement()
        return N("expr", tok, expr=expr)

    def end_statement(self) -> None:
        if not self.accept(";"):
            found = self.tok.value or "fin du fichier"
            self.fail("SYNTAX_ERROR", f"« ; » attendu, trouvé « {found} ».")

    def st_echo(self) -> N:
        at = self.next()
        args = [self.expression()]
        while self.accept(","):
            args.append(self.expression())
        self.end_statement()
        return N("echo", at, args=args)

    def st_if(self) -> N:
        at = self.next()
        clauses = []
        self.expect("(")
        test = self.expression()
        self.expect(")")
        clauses.append((test, self.block()))
        orelse = None
        while True:
            if self.is_word("elseif") or self.is_word("else") and self.is_word("if", offset=1):
                if self.is_word("else"):
                    self.next()
                self.next()
                self.expect("(")
                test = self.expression()
                self.expect(")")
                clauses.append((test, self.block()))
                continue
            if self.is_word("else"):
                self.next()
                orelse = self.block()
            break
        return N("if", at, clauses=clauses, orelse=orelse)

    def st_while(self) -> N:
        at = self.next()
        self.expect("(")
        test = self.expression()
        self.expect(")")
        return N("while", at, test=test, body=self.block())

    def st_do(self) -> N:
        at = self.next()
        body = self.block()
        self.expect_word("while")
        self.expect("(")
        test = self.expression()
        self.expect(")")
        self.end_statement()
        return N("dowhile", at, test=test, body=body)

    def st_for(self) -> N:
        at = self.next()
        self.expect("(")
        parts: list[list[N]] = []
        for end in (";", ";", ")"):
            items: list[N] = []
            if not self.is_op(end):
                items.append(self.expression())
                while self.accept(","):
                    items.append(self.expression())
            self.expect(end)
            parts.append(items)
        return N("for", at, init=parts[0], test=parts[1], step=parts[2], body=self.block())

    def st_foreach(self) -> N:
        at = self.next()
        self.expect("(")
        subject = self.expression()
        self.expect_word("as")
        key = None
        value = self.foreach_target()
        if self.accept("=>"):
            key, value = value, self.foreach_target()
            if key.kind != "var":
                self.fail("UNSUPPORTED_CONSTRUCT", "La clé d'un foreach doit être une variable.", key)
        self.expect(")")
        return N("foreach", at, subject=subject, key=key, value=value, body=self.block())

    def foreach_target(self) -> N:
        if self.is_op("&"):
            self.fail("REFERENCE_UNSUPPORTED", "foreach par référence (&$v) n'est pas pris en charge.")
        if self.is_op("[") or self.is_word("list"):
            self.fail("UNSUPPORTED_CONSTRUCT", "La déstructuration dans un foreach n'est pas prise en charge.")
        if self.tok.kind != "var":
            self.fail("SYNTAX_ERROR", "Variable attendue après as.")
        token = self.next()
        return N("var", token, name=token.value)

    def st_switch(self) -> N:
        at = self.next()
        self.expect("(")
        subject = self.expression()
        self.expect(")")
        self.expect("{")
        cases: list[tuple[N | None, list[N], Token]] = []
        while not self.accept("}"):
            label = self.tok
            if self.is_word("case"):
                self.next()
                test: N | None = self.expression()
            elif self.is_word("default"):
                self.next()
                test = None
            else:
                self.fail("SYNTAX_ERROR", f"case ou default attendu, trouvé « {self.tok.value} ».")
            if not self.accept(":"):
                self.expect(";")
            body: list[N] = []
            while not (self.is_word("case", "default") or self.is_op("}")):
                if self.tok.kind == "eof":
                    self.fail("SYNTAX_ERROR", "« } » attendu avant la fin du fichier.")
                if self.accept(";"):
                    continue
                body.append(self.statement())
            cases.append((test, body, label))
        return N("switch", at, subject=subject, cases=cases)

    def st_break(self) -> N:
        return self.jump("break")

    def st_continue(self) -> N:
        return self.jump("continue")

    def jump(self, kind: str) -> N:
        at = self.next()
        depth = 1
        if self.tok.kind == "int":
            depth = int(self.next().value)
        self.end_statement()
        return N(kind, at, depth=depth)

    def st_return(self) -> N:
        at = self.next()
        value = None if self.is_op(";") else self.expression()
        self.end_statement()
        return N("return", at, value=value)

    def st_try(self) -> N:
        at = self.next()
        if not self.is_op("{"):
            self.fail("SYNTAX_ERROR", "« { » attendu après try.")
        body = self.block()
        catches = []
        while self.is_word("catch"):
            catch_at = self.next()
            self.expect("(")
            types = [self.class_name()]
            while self.accept("|"):
                types.append(self.class_name())
            var = None
            if self.tok.kind == "var":
                var = self.next().value
            self.expect(")")
            if not self.is_op("{"):
                self.fail("SYNTAX_ERROR", "« { » attendu après catch (...).")
            catches.append(N("catch", catch_at, types=types, var=var, body=self.block()))
        final = None
        if self.is_word("finally"):
            self.next()
            final = self.block()
        if not catches and final is None:
            self.fail("SYNTAX_ERROR", "try sans catch ni finally.", at)
        return N("try", at, body=body, catches=catches, final=final)

    def class_name(self) -> str:
        if self.is_op("\\"):
            self.next()
        return self.name().value

    def st_unset(self) -> N:
        at = self.next()
        self.expect("(")
        targets = [self.expression()]
        while self.accept(","):
            if self.is_op(")"):
                break
            targets.append(self.expression())
        self.expect(")")
        self.end_statement()
        return N("unset", at, targets=targets)

    def st_const(self, top: bool = False) -> N:
        at = self.next()
        if not top:
            self.fail("UNSUPPORTED_CONSTRUCT", "const n'est pris en charge qu'au niveau du fichier.", at)
        items = []
        while True:
            name = self.name()
            self.expect("=")
            items.append((name.value, self.expression(), name))
            if not self.accept(","):
                break
        self.end_statement()
        return N("const", at, items=items)

    def class_declaration(self, top: bool) -> N:
        """Only `class Name extends AnException {}`: an exception of the program, without members."""
        at = self.next()
        if not top:
            self.fail("CLASS_UNSUPPORTED", "Une classe déclarée dans un bloc n'est pas prise en charge.", at)
        name = self.name()
        parent = None
        if self.is_word("extends"):
            self.next()
            parent = self.class_name()
        if self.is_word("implements"):
            self.fail("CLASS_UNSUPPORTED", "implements (interfaces) n'est pas pris en charge.")
        self.expect("{")
        if not self.accept("}"):
            self.fail("CLASS_UNSUPPORTED", "Les classes ne sont prises en charge que pour déclarer une exception sans membres : "
                      "class MonErreur extends Exception {}.", at)
        return N("class", at, name=name.value, parent=parent, name_token=name)

    # -- functions -----------------------------------------------------------------------------
    def function(self) -> N:
        at = self.next()
        if self.is_op("&"):
            self.fail("REFERENCE_UNSUPPORTED", "Une fonction qui rend une référence (function &f) n'est pas prise en charge.")
        name = self.name()
        params = self.parameters()
        rtype = self.return_type()
        if not self.is_op("{"):
            self.fail("SYNTAX_ERROR", "« { » attendu : corps de la fonction.")
        self.function_depth += 1
        try:
            body = self.block()
        finally:
            self.function_depth -= 1
        return N("function", at, name=name.value, params=params, rtype=rtype, body=body)

    def parameters(self) -> list[N]:
        self.expect("(")
        params: list[N] = []
        while not self.accept(")"):
            at = self.tok
            if self.is_word("public", "private", "protected", "readonly"):
                self.fail("CLASS_UNSUPPORTED", "La promotion de propriétés n'est pas prise en charge.")
            ptype = None
            if not (self.tok.kind == "var" or self.is_op("&") or self.is_op("...")):
                ptype = self.type_text()
            if self.is_op("&"):
                self.fail("REFERENCE_UNSUPPORTED", "Le passage par référence (&$x) n'est pas pris en charge.")
            variadic = self.accept("...")
            if self.tok.kind != "var":
                self.fail("SYNTAX_ERROR", "Paramètre attendu ($nom).")
            name = self.next()
            default = None
            if self.accept("="):
                default = self.expression()
            params.append(N("param", at, name=name.value, type=ptype, default=default, variadic=variadic))
            if not self.accept(","):
                self.expect(")")
                break
        return params

    def return_type(self) -> str | None:
        if self.accept(":"):
            return self.type_text()
        return None

    def type_text(self) -> str:
        """A declared type, as written but in lower case for the built-in types: ?int, int|string, mixed…"""
        parts = []
        nullable = self.accept("?")
        while True:
            if self.is_op("("):
                self.fail("UNSUPPORTED_CONSTRUCT", "Les types DNF ((A&B)|C) ne sont pas pris en charge.")
            token = self.name()
            word = token.value.lower()
            parts.append(word if word in _TYPE_WORDS else token.value)
            if self.is_op("&") and self.ahead().kind != "var" and not self.is_op("...", 1):
                self.fail("UNSUPPORTED_CONSTRUCT", "Les types intersection (A&B) ne sont pas pris en charge.")
            if not self.accept("|"):
                break
        return ("?" if nullable else "") + "|".join(parts)

    # -- expressions ------------------------------------------------------------------------------
    def expression(self) -> N:
        return self.keyword_binary(0)

    def keyword_binary(self, level: int) -> N:
        """`or`, `xor`, `and`: below the assignment."""
        if level > 2:
            return self.assignment()
        left = self.keyword_binary(level + 1)
        word = ("or", "xor", "and")[level]
        while self.is_word(word):
            at = self.next()
            right = self.keyword_binary(level + 1)
            left = N("binary", at, op={"or": "||", "and": "&&", "xor": "xor"}[word], left=left, right=right)
        return left

    def assignment(self) -> N:
        tok = self.tok
        if (tok.kind == "op" and tok.value == "[" or self.is_word("list")) and self.is_destructuring():
            targets = self.destructure_targets()
            at = self.expect("=")
            if self.is_op("&"):
                self.fail("REFERENCE_UNSUPPORTED", "L'affectation par référence (=&) n'est pas prise en charge.")
            return N("destructure", at, targets=targets, value=self.assignment())
        if tok.kind == "ident" and tok.value.lower() in ("throw", "print", "fn", "function", "static", "yield", "include", "require",
                                                          "require_once", "include_once"):
            return self.ternary()
        left = self.ternary()
        if self.tok.kind == "op" and self.tok.value in ASSIGN_OPS:
            at = self.next()
            if left.kind not in ("var", "index"):
                self.fail("SYNTAX_ERROR", "Affectation à autre chose qu'une variable ou un élément de tableau.", at)
            if at.value == "=" and self.is_op("&"):
                self.fail("REFERENCE_UNSUPPORTED", "L'affectation par référence (=&) n'est pas prise en charge.")
            value = self.assignment()
            return N("assign", at, op=at.value, target=left, value=value)
        return left

    def is_destructuring(self) -> bool:
        """`[$a, $b] = …` or `list($a, $b) = …`: the bracket closes before an `=`."""
        depth = 0
        index = self.pos
        while index < len(self.tokens):
            token = self.tokens[index]
            if token.kind == "op" and token.value in "([{":
                depth += 1
            elif token.kind == "op" and token.value in ")]}":
                depth -= 1
                if depth == 0:
                    following = self.tokens[index + 1] if index + 1 < len(self.tokens) else token
                    return following.kind == "op" and following.value == "="
            elif token.kind == "eof":
                return False
            index += 1
        return False

    def destructure_targets(self) -> list[N | None]:
        if self.is_word("list"):
            self.next()
            self.expect("(")
            close = ")"
        else:
            self.expect("[")
            close = "]"
        targets: list[N | None] = []
        while not self.accept(close):
            if self.is_op(","):
                self.next()
                targets.append(None)
                continue
            if self.is_op("[") or self.is_word("list"):
                self.fail("UNSUPPORTED_CONSTRUCT", "La déstructuration imbriquée n'est pas prise en charge.")
            target = self.ternary()
            if self.is_op("=>"):
                self.fail("UNSUPPORTED_CONSTRUCT", "La déstructuration par clés (['a' => $x]) n'est pas prise en charge.")
            if target.kind not in ("var", "index"):
                self.fail("SYNTAX_ERROR", "Variable attendue dans une déstructuration.", target)
            targets.append(target)
            if not self.accept(","):
                self.expect(close)
                break
        return targets

    def ternary(self) -> N:
        test = self.binary(0)
        while self.is_op("?"):
            at = self.next()
            if self.accept(":"):
                yes = None
            else:
                yes = self.assignment()
                self.expect(":", "dans l'opérateur ternaire")
            no = self.assignment_operand()
            if no.kind == "ternary" and not getattr(no, "parenthesized", False) and yes is not None:
                self.fail("SYNTAX_ERROR", "Les ternaires imbriqués sans parenthèses sont interdits depuis PHP 8.", at)
            test = N("ternary", at, test=test, yes=yes, no=no)
            if self.is_op("?") and yes is not None:
                self.fail("SYNTAX_ERROR", "Les ternaires imbriqués sans parenthèses sont interdits depuis PHP 8.")
        return test

    def assignment_operand(self) -> N:
        """The last operand of `?:`: an assignment may follow (`$a ? $b : $c = 1` is `$a ? $b : ($c = 1)`)."""
        left = self.binary(0)
        if self.tok.kind == "op" and self.tok.value in ASSIGN_OPS and left.kind in ("var", "index"):
            at = self.next()
            return N("assign", at, op=at.value, target=left, value=self.assignment())
        return left

    def binary(self, level: int) -> N:
        if level >= len(_LEVELS):
            return self.instanceof()
        ops = _LEVELS[level]
        left = self.binary(level + 1)
        if ops == ("??",):
            if self.is_op("??"):
                at = self.next()
                right = self.binary(level)  # right-associative
                return N("binary", at, op="??", left=left, right=right)
            return left
        comparison = ops[0] in ("==", "<")
        while self.tok.kind == "op" and self.tok.value in ops:
            at = self.next()
            right = self.binary(level + 1)
            if self.tok.kind == "op" and self.tok.value in ASSIGN_OPS and right.kind in ("var", "index"):
                assign_at = self.next()
                right = N("assign", assign_at, op=assign_at.value, target=right, value=self.assignment())
            left = N("binary", at, op=at.value, left=left, right=right)
            if comparison and self.tok.kind == "op" and self.tok.value in ops:
                self.fail("SYNTAX_ERROR", f"Les opérateurs de comparaison ne s'enchaînent pas sans parenthèses ({at.value}).")
        return left

    def instanceof(self) -> N:
        left = self.unary()
        while self.is_word("instanceof"):
            at = self.next()
            left = N("instanceof", at, expr=left, cls=self.class_name())
        return left

    def unary(self) -> N:
        tok = self.tok
        if tok.kind == "op" and tok.value == "!":
            self.next()
            operand = self.unary()
            if self.tok.kind == "op" and self.tok.value in ASSIGN_OPS and operand.kind in ("var", "index"):
                at = self.next()
                operand = N("assign", at, op=at.value, target=operand, value=self.assignment())
            return N("unary", tok, op="!", operand=operand)
        if tok.kind == "op" and tok.value in ("-", "+", "~"):
            self.next()
            return N("unary", tok, op=tok.value, operand=self.unary())
        if tok.kind == "op" and tok.value == "@":
            self.fail("UNSUPPORTED_CONSTRUCT", "L'opérateur @ (erreurs masquées) n'est pas pris en charge.")
        if tok.kind == "cast":
            self.next()
            if tok.value in ("object", "unset"):
                self.fail("UNSUPPORTED_CONSTRUCT", f"La conversion ({tok.value}) n'est pas prise en charge.")
            return N("cast", tok, type=tok.value, operand=self.unary())
        if tok.kind == "op" and tok.value in ("++", "--"):
            self.next()
            target = self.unary()
            if target.kind not in ("var", "index"):
                self.fail("SYNTAX_ERROR", f"{tok.value} s'applique à une variable.", tok)
            return N("incdec", tok, op=tok.value, prefix=True, target=target)
        return self.power()

    def power(self) -> N:
        base = self.postfix()
        if self.is_op("**"):
            at = self.next()
            exponent = self.unary()  # right-associative, and -2 ** 2 is -(2 ** 2)
            return N("binary", at, op="**", left=base, right=exponent)
        return base

    def postfix(self) -> N:
        node = self.primary()
        while True:
            tok = self.tok
            if tok.kind == "op" and tok.value == "[":
                self.next()
                if self.accept("]"):
                    node = N("index", tok, base=node, key=None)
                    continue
                key = self.expression()
                self.expect("]")
                node = N("index", tok, base=node, key=key)
            elif tok.kind == "op" and tok.value == "{" and node.kind in ("var", "index"):
                self.fail("SYNTAX_ERROR", "L'accès $s{0} n'existe plus en PHP 8 : écrivez $s[0].")
            elif tok.kind == "op" and tok.value == "(" and node.kind in ("var", "index", "closure", "arrow"):
                node = N("callvar", tok, callee=node, args=self.arguments())
            elif tok.kind == "op" and tok.value in ("->", "?->"):
                if self.ahead().kind == "ident" and self.ahead().value in ("getMessage", "getCode"):
                    node = self.method_call(node)
                    continue
                self.fail("OBJECT_UNSUPPORTED", "Les objets (->) ne sont pas pris en charge, sauf les méthodes getMessage() et getCode() "
                          "d'une exception.")
            elif tok.kind == "op" and tok.value == "::":
                self.fail("CLASS_UNSUPPORTED", "Les membres de classe (::) ne sont pas pris en charge.")
            elif tok.kind == "op" and tok.value in ("++", "--") and node.kind in ("var", "index"):
                self.next()
                node = N("incdec", tok, op=tok.value, prefix=False, target=node)
            else:
                return node

    def method_call(self, node: N) -> N:
        at = self.next()
        name = self.name()
        if name.value not in ("getMessage", "getCode"):
            self.fail("OBJECT_UNSUPPORTED", f"La méthode {name.value}() n'est pas prise en charge (seulement getMessage() et getCode()).", name)
        self.expect("(")
        self.expect(")")
        return N("method", at, object=node, name=name.value)

    def arguments(self) -> list[N]:
        self.expect("(")
        args: list[N] = []
        while not self.accept(")"):
            at = self.tok
            if self.is_op("..."):
                self.next()
                if self.is_op(")"):
                    self.fail("UNSUPPORTED_CONSTRUCT", "La syntaxe callable de première classe f(...) n'est pas prise en charge.")
                args.append(N("spread", at, expr=self.expression()))
            elif self.tok.kind == "ident" and self.is_op(":", 1) and not self.is_op("::", 1):
                self.fail("UNSUPPORTED_CONSTRUCT", "Les arguments nommés (nom: valeur) ne sont pas pris en charge.")
            elif self.is_op("&"):
                self.fail("REFERENCE_UNSUPPORTED", "Le passage par référence n'est pas pris en charge.")
            else:
                args.append(self.expression())
            if not self.accept(","):
                self.expect(")")
                break
        return args

    def primary(self) -> N:
        tok = self.tok
        kind = tok.kind
        if kind == "var":
            self.next()
            if tok.value == "this":
                self.fail("OBJECT_UNSUPPORTED", "$this (objets) n'est pas pris en charge.", tok)
            if tok.value == "GLOBALS":
                self.fail("GLOBAL_UNSUPPORTED", "$GLOBALS n'est pas pris en charge.", tok)
            if tok.value in ("_GET", "_POST", "_SERVER", "_COOKIE", "_SESSION", "_FILES", "_ENV", "_REQUEST", "argv", "argc"):
                self.fail("UNSUPPORTED_CONSTRUCT", f"${tok.value} n'est pas pris en charge.", tok)
            return N("var", tok, name=tok.value)
        if kind == "int":
            self.next()
            return N("int", tok, value=int(tok.value))
        if kind == "float":
            self.next()
            return N("float", tok, value=float(tok.value))
        if kind == "str":
            self.next()
            return N("str", tok, value=tok.value)
        if kind == "interp":
            self.next()
            return N("interp", tok, parts=[p if isinstance(p, str) else self.embedded(p) for p in tok.parts])
        if kind == "op":
            if tok.value == "(":
                self.next()
                inner = self.expression()
                self.expect(")")
                inner.parenthesized = True  # type: ignore[attr-defined]
                return inner
            if tok.value == "[":
                return self.array_literal("[", "]")
            if tok.value == "&":
                self.fail("REFERENCE_UNSUPPORTED", "Les références (&) ne sont pas prises en charge.")
            if tok.value == "$":
                self.fail("UNSUPPORTED_CONSTRUCT", "Les variables variables ($$x) ne sont pas prises en charge.")
            self.fail("SYNTAX_ERROR", f"Expression attendue, trouvé « {tok.value} ».")
        if kind == "ident":
            return self.word()
        if kind == "eof":
            self.fail("SYNTAX_ERROR", "Expression attendue avant la fin du fichier.")
        self.fail("SYNTAX_ERROR", f"Expression attendue, trouvé « {tok.value} ».")

    def embedded(self, part: object) -> N:
        """An expression interpolated in a double-quoted string, parsed again from its text."""
        assert isinstance(part, tuple)
        text, line, col, _simple = part
        try:
            tokens, _ = tokenize("<?php " + text)
        except LexError as exc:
            raise ParseFailure(exc.code, exc.message, line, col) from None
        for token in tokens:
            token.line, token.col = line, col
        inner = Parser(tokens)
        expr = inner.expression()
        if inner.tok.kind != "eof":
            raise ParseFailure("SYNTAX_ERROR", f"Interpolation invalide : {text}.", line, col)
        return expr

    def array_literal(self, opener: str, closer: str) -> N:
        at = self.expect(opener)
        items: list[tuple[N | None, N, bool]] = []
        while not self.accept(closer):
            if self.is_op(","):
                self.fail("SYNTAX_ERROR", "Élément vide dans un tableau.")
            if self.is_op("&"):
                self.fail("REFERENCE_UNSUPPORTED", "Les références (&) ne sont pas prises en charge.")
            if self.accept("..."):
                items.append((None, self.expression(), True))
            else:
                value = self.expression()
                if self.accept("=>"):
                    if self.is_op("&"):
                        self.fail("REFERENCE_UNSUPPORTED", "Les références (&) ne sont pas prises en charge.")
                    items.append((value, self.expression(), False))
                else:
                    items.append((None, value, False))
            if not self.accept(","):
                self.expect(closer)
                break
        return N("array", at, items=items)

    def word(self) -> N:
        tok = self.tok
        word = tok.value.lower()
        if word in ("true", "false"):
            self.next()
            return N("bool", tok, value=word == "true")
        if word == "null":
            self.next()
            return N("null", tok)
        if word == "array" and self.is_op("(", 1):
            self.next()
            return self.array_literal("(", ")")
        if word == "list" and self.is_op("(", 1):
            self.fail("UNSUPPORTED_CONSTRUCT", "list(...) n'est pris en charge qu'à gauche d'une affectation.")
        if word in ("isset", "empty"):
            self.next()
            args = self.arguments()
            if word == "empty" and len(args) != 1 or not args:
                self.fail("SYNTAX_ERROR", f"{word}() attend {'un argument' if word == 'empty' else 'des arguments'}.", tok)
            return N(word, tok, args=args)
        if word == "print":
            self.next()
            return N("print", tok, expr=self.assignment())
        if word == "throw":
            self.next()
            return N("throw", tok, expr=self.assignment())
        if word in ("exit", "die"):
            self.next()
            value = None
            if self.accept("("):
                if not self.accept(")"):
                    value = self.expression()
                    self.expect(")")
            return N("exit", tok, value=value)
        if word in ("require", "require_once"):
            self.next()
            return N("require", tok, once=word == "require_once", path=self.assignment())
        if word in ("include", "include_once"):
            self.fail("INCLUDE_UNSUPPORTED", f"{word} n'est pas pris en charge : utilisez require_once.")
        if word == "new":
            self.next()
            if self.is_word("class"):
                self.fail("CLASS_UNSUPPORTED", "Les classes anonymes ne sont pas prises en charge.")
            cls = self.class_name()
            args = self.arguments() if self.is_op("(") else []
            return N("new", tok, cls=cls, args=args)
        if word == "fn" or word == "static" and self.is_word("fn", offset=1):
            if word == "static":
                self.next()
            return self.arrow_function()
        if word == "function" or word == "static" and self.is_word("function", offset=1):
            if word == "static":
                self.next()
            return self.closure()
        if word == "match" and self.is_op("(", 1):
            return self.match()
        if word in _REFUSED_WORDS:
            code, message = _REFUSED_WORDS[word]
            self.fail(code, message)
        if word in ("__line__",):
            self.next()
            return N("int", tok, value=tok.line)
        if word in ("__file__", "__dir__", "__function__"):
            self.next()
            return N("magic", tok, name=word)
        if word in ("__class__", "__method__", "__namespace__", "__trait__", "__compiler_halt_offset__"):
            self.fail("UNSUPPORTED_CONSTRUCT", f"{tok.value} n'est pas pris en charge.")
        self.next()
        if self.is_op("("):
            return N("call", tok, name=tok.value, args=self.arguments())
        if self.is_op("::"):
            self.fail("CLASS_UNSUPPORTED", "Les membres de classe (::) ne sont pas pris en charge.")
        return N("const", tok, name=tok.value)

    def arrow_function(self) -> N:
        at = self.next()
        if self.is_op("&"):
            self.fail("REFERENCE_UNSUPPORTED", "Une fonction fléchée qui rend une référence n'est pas prise en charge.")
        params = self.parameters()
        rtype = self.return_type()
        self.expect("=>")
        return N("arrow", at, params=params, rtype=rtype, body=self.assignment())

    def closure(self) -> N:
        at = self.next()
        if self.is_op("&"):
            self.fail("REFERENCE_UNSUPPORTED", "Une fonction qui rend une référence n'est pas prise en charge.")
        params = self.parameters()
        uses: list[Token] = []
        if self.is_word("use"):
            self.next()
            self.expect("(")
            while not self.accept(")"):
                if self.is_op("&"):
                    self.fail("REFERENCE_UNSUPPORTED", "use (&$x) (capture par référence) n'est pas pris en charge.")
                if self.tok.kind != "var":
                    self.fail("SYNTAX_ERROR", "Variable attendue dans use (...).")
                uses.append(self.next())
                if not self.accept(","):
                    self.expect(")")
                    break
        rtype = self.return_type()
        if not self.is_op("{"):
            self.fail("SYNTAX_ERROR", "« { » attendu : corps de la fonction anonyme.")
        self.function_depth += 1
        try:
            body = self.block()
        finally:
            self.function_depth -= 1
        return N("closure", at, params=params, uses=[u.value for u in uses], use_tokens=uses, rtype=rtype, body=body)

    def match(self) -> N:
        at = self.next()
        self.expect("(")
        subject = self.expression()
        self.expect(")")
        self.expect("{")
        arms: list[tuple[list[N] | None, N, Token]] = []
        while not self.accept("}"):
            arm_at = self.tok
            if self.is_word("default") and (self.is_op("=>", 1) or self.is_op(",", 1)):
                self.next()
                conditions = None
            else:
                conditions = [self.expression()]
                while self.accept(","):
                    if self.is_op("=>"):
                        break
                    conditions.append(self.expression())
            self.expect("=>")
            arms.append((conditions, self.expression(), arm_at))
            if not self.accept(","):
                self.expect("}")
                break
        return N("match", at, subject=subject, arms=arms)


def parse(tokens: list[Token]) -> list[N]:
    return Parser(tokens).program()
