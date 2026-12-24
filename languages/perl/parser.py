"""Syntax of the Perl subset: tokens to a small tree, checked and typed later by `lower`.

Every construction outside the subset stops the parse with the code that names it, so a file is never
translated in part. Perl parses a call without parentheses according to what the name is (a named unary
operator takes one argument, a list operator takes the rest of the list, a sub must be declared above):
the parser keeps the same rules.
"""

from __future__ import annotations

from typing import Any, NoReturn

from .lexer import LexError, Token, tokenize

_ASSIGN = frozenset({"=", "+=", "-=", "*=", "/=", ".=", "%=", "**=", "x=", "||=", "&&=", "//="})
_BITWISE = frozenset({"&", "|", "^", "<<", ">>", "~", "&=", "|=", "^=", "<<=", ">>="})
# Binary operators from `||` up to `=~`, lowest precedence first.
_LEVELS: list[tuple[str, ...]] = [
    ("||", "//"), ("&&",), ("==", "!=", "<=>", "eq", "ne", "cmp"), ("<", ">", "<=", ">=", "lt", "gt", "le", "ge"),
]
# Named unary operators: one argument, which binds tighter than a comparison and looser than + or `.`.
NAMED_UNARY = frozenset({
    "defined", "ref", "scalar", "lc", "uc", "lcfirst", "ucfirst", "length", "chr", "ord", "int", "abs", "sqrt", "log", "exp",
    "sin", "cos", "hex", "oct", "quotemeta", "rand", "srand", "exists", "delete", "each", "keys", "values", "shift", "pop",
    "exit", "undef", "chomp", "chop", "fc", "lock", "caller", "local", "umask", "sleep", "chdir", "rmdir", "readline",
})
# List operators: they take the rest of the list.
LIST_OPERATORS = frozenset({
    "print", "say", "printf", "sprintf", "join", "push", "unshift", "splice", "die", "warn", "reverse", "sort", "map", "grep",
    "split", "unlink", "open", "close", "binmode", "system", "exec", "atan2", "index", "rindex", "substr", "pack", "unpack",
    "sprintf", "wantarray", "first", "any", "all", "none", "sum", "sum0", "max", "min", "maxstr", "minstr", "reduce", "uniq",
    "uniqnum", "shuffle", "floor", "ceil", "fmod", "pow", "chomp", "chop", "kill", "bless", "return",
})
BLOCK_FUNCTIONS = frozenset({"sort", "map", "grep", "first", "any", "all", "none", "reduce", "sum", "max", "min"})
_REFUSED_WORDS = {
    "local": ("LOCAL_UNSUPPORTED", "local n'est pas pris en charge : utilisez une variable my."),
    "goto": ("UNSUPPORTED_CONSTRUCT", "goto n'est pas pris en charge."),
    "redo": ("UNSUPPORTED_CONSTRUCT", "redo n'est pas pris en charge."),
    "format": ("UNSUPPORTED_CONSTRUCT", "Les formats (format … .) ne sont pas pris en charge."),
    "BEGIN": ("UNSUPPORTED_CONSTRUCT", "Les blocs BEGIN ne sont pas pris en charge."),
    "END": ("UNSUPPORTED_CONSTRUCT", "Les blocs END ne sont pas pris en charge."),
    "INIT": ("UNSUPPORTED_CONSTRUCT", "Les blocs INIT ne sont pas pris en charge."),
    "CHECK": ("UNSUPPORTED_CONSTRUCT", "Les blocs CHECK ne sont pas pris en charge."),
    "given": ("UNSUPPORTED_CONSTRUCT", "given/when n'est pas pris en charge."),
    "when": ("UNSUPPORTED_CONSTRUCT", "given/when n'est pas pris en charge."),
    "tie": ("UNSUPPORTED_CONSTRUCT", "tie n'est pas pris en charge."),
    "bless": ("CLASS_UNSUPPORTED", "Les objets (bless) ne sont pas pris en charge."),
    "class": ("CLASS_UNSUPPORTED", "Les classes ne sont pas prises en charge."),
    "require": ("REQUIRE_UNSUPPORTED", "require n'est pas pris en charge : chargez un module du projet avec use."),
    "do": ("UNSUPPORTED_CONSTRUCT", "do { … } et do FICHIER ne sont pas pris en charge."),
    "wantarray": ("CONTEXT_UNSUPPORTED", "wantarray n'est pas pris en charge : une sub rend une valeur ou une liste, toujours la même."),
    "__PACKAGE__": ("UNSUPPORTED_CONSTRUCT", "__PACKAGE__ n'est pas pris en charge."),
    "__SUB__": ("UNSUPPORTED_CONSTRUCT", "__SUB__ n'est pas pris en charge."),
    "STDIN": ("UNSUPPORTED_CONSTRUCT", "La lecture de l'entrée (STDIN) n'est pas prise en charge."),
}
_MODIFIERS = frozenset({"if", "unless", "while", "until", "for", "foreach"})
# What ends the list of a list operator written without parentheses.
_LIST_END = frozenset({";", ")", "]", "}", ":", "or", "and", "xor", "if", "unless", "while", "until", "for", "foreach", "not"})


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
    def __init__(self, tokens: list[Token], line_offset: int = 0) -> None:
        self.tokens, self.pos = tokens, 0
        self.subs: set[str] = set()  # subs declared above: callable without parentheses
        self.imported: set[str] = set()  # functions imported by use Module qw(…)
        # Names without arguments: use constant, and the names in capitals a module exports (its constants, by convention).
        self.constants: set[str] = set()
        self.signatures = False
        self.line_offset = line_offset

    # -- tokens -------------------------------------------------------------------------------
    @property
    def tok(self) -> Token:
        return self.tokens[self.pos]

    def peek(self, n: int = 1) -> Token:
        return self.tokens[min(self.pos + n, len(self.tokens) - 1)]

    def advance(self) -> Token:
        token = self.tokens[self.pos]
        self.pos = min(self.pos + 1, len(self.tokens) - 1)
        return token

    def at(self, value: str) -> bool:
        return self.tok.kind == "op" and self.tok.value == value

    def at_word(self, value: str) -> bool:
        return self.tok.kind == "ident" and self.tok.value == value

    def accept(self, value: str) -> bool:
        if self.at(value):
            self.advance()
            return True
        return False

    def expect(self, value: str, what: str = "") -> Token:
        if not self.at(value):
            found = self.tok.value or "fin du fichier"
            self.fail("PARSE_ERROR", f"« {value} » attendu{' ' + what if what else ''}, trouvé « {found} ».")
        return self.advance()

    def fail(self, code: str, message: str, at: Token | N | None = None) -> NoReturn:
        where = at or self.tok
        raise ParseFailure(code, message, where.line, where.col)

    # -- statements -------------------------------------------------------------------------------
    def program(self) -> list[N]:
        out = []
        while self.tok.kind != "eof":
            stmt = self.statement()
            if stmt is not None:
                out.append(stmt)
        return out

    def block(self) -> list[N]:
        self.expect("{", "pour ouvrir le bloc")
        out = []
        while not self.at("}"):
            if self.tok.kind == "eof":
                self.fail("PARSE_ERROR", "« } » attendu pour fermer le bloc.")
            stmt = self.statement()
            if stmt is not None:
                out.append(stmt)
        self.advance()
        return out

    def statement(self) -> N | None:
        token = self.tok
        if self.accept(";"):
            return None
        if self.at("{"):
            return N("bare", token, body=self.block())
        if token.kind == "ident":
            word = token.value
            if self.peek().kind == "op" and self.peek().value == ":" and word.isupper():
                self.fail("UNSUPPORTED_CONSTRUCT", f"Les étiquettes de boucle ({word}:) ne sont pas prises en charge.")
            if word in ("BEGIN", "END", "INIT", "CHECK") and self.peek().value == "{":
                self.fail(*_REFUSED_WORDS[word])
            if word == "sub" and self.peek().kind == "ident":
                return self.sub_definition()
            if word in ("use", "no"):
                return self.use()
            if word == "package":
                return self.package()
            if word in ("if", "unless"):
                return self.if_statement()
            if word in ("while", "until"):
                self.advance()
                self.expect("(", f"après {word}")
                cond = N("num", token, value="1", numkind="int") if self.at(")") else self.expr()
                self.expect(")")
                body = self.block()
                if self.at_word("continue"):
                    self.fail("UNSUPPORTED_CONSTRUCT", "Les blocs continue ne sont pas pris en charge.")
                return N("while", token, cond=cond, body=body, until=word == "until")
            if word in ("for", "foreach"):
                return self.for_statement()
            if word == "do" and self.peek().value == "{":
                self.fail("UNSUPPORTED_CONSTRUCT", "do { … } while/until n'est pas pris en charge : écrivez une boucle while.")
            if word == "return":
                self.advance()
                value = None if self.at(";") or self.at("}") or self.at_modifier() else self.expr()
                return self.finish(N("return", token, value=value))
            if word in ("last", "next"):
                self.advance()
                if self.tok.kind == "ident" and self.tok.value.isupper():
                    self.fail("UNSUPPORTED_CONSTRUCT", f"{word} avec une étiquette n'est pas pris en charge.")
                return self.finish(N(word, token))
        return self.finish(N("expr", token, expr=self.expr()))

    def at_modifier(self) -> bool:
        return self.tok.kind == "ident" and self.tok.value in _MODIFIERS

    def finish(self, stmt: N) -> N:
        """A statement modifier (`… if c;`), then the end of the statement."""
        if self.at_modifier():
            word = self.advance().value
            cond = self.expr()
            if word in ("if", "unless"):
                stmt = N("if", stmt, clauses=[(cond, [stmt])], else_body=None, negate=word == "unless", modifier=True)
            elif word in ("while", "until"):
                stmt = N("while", stmt, cond=cond, body=[stmt], until=word == "until", modifier=True)
            else:
                stmt = N("foreach", stmt, var=None, list=cond, body=[stmt], modifier=True)
        if not self.at("}"):
            self.expect(";", "en fin d'instruction")
        return stmt

    def if_statement(self) -> N:
        token = self.advance()
        clauses = []
        self.expect("(", f"après {token.value}")
        cond = self.expr()
        self.expect(")")
        clauses.append((cond, self.block()))
        else_body = None
        while self.at_word("elsif"):
            self.advance()
            self.expect("(", "après elsif")
            cond = self.expr()
            self.expect(")")
            clauses.append((cond, self.block()))
        if self.at_word("else"):
            self.advance()
            else_body = self.block()
        return N("if", token, clauses=clauses, else_body=else_body, negate=token.value == "unless", modifier=False)

    def for_statement(self) -> N:
        token = self.advance()
        var = None
        if self.at_word("my") or self.at_word("our"):
            if self.tok.value == "our":
                self.fail("UNSUPPORTED_CONSTRUCT", "for our $x n'est pas pris en charge : écrivez for my $x.")
            self.advance()
            if self.tok.kind != "var" or self.tok.extra["sigil"] != "$":
                self.fail("PARSE_ERROR", "Variable scalaire attendue après for my.")
            var = self.advance()
        elif self.tok.kind == "var":
            self.fail("UNSUPPORTED_CONSTRUCT", "for $x (…) sans my n'est pas pris en charge : écrivez for my $x (…).")
        self.expect("(", f"après {token.value}")
        if var is None and (self.at(";") or self.has_semicolon_before_paren()):
            init = None if self.at(";") else self.expr()
            self.expect(";")
            cond = None if self.at(";") else self.expr()
            self.expect(";")
            update = None if self.at(")") else self.expr()
            self.expect(")")
            return N("cfor", token, init=init, cond=cond, update=update, body=self.block())
        items = N("list", token, items=[]) if self.at(")") else self.expr()
        self.expect(")")
        return N("foreach", token, var=var, list=items, body=self.block(), modifier=False)

    def has_semicolon_before_paren(self) -> bool:
        depth = 0
        for token in self.tokens[self.pos:]:
            if token.kind != "op":
                continue
            if token.value in ("(", "[", "{"):
                depth += 1
            elif token.value in (")", "]", "}"):
                if depth == 0:
                    return False
                depth -= 1
            elif token.value == ";" and depth == 0:
                return True
        return False

    def sub_definition(self) -> N:
        token = self.advance()
        name_token = self.advance()
        name = name_token.value
        if "::" in name:
            self.fail("UNSUPPORTED_CONSTRUCT", f"Une sub d'un autre paquet ({name}) n'est pas prise en charge.", name_token)
        self.subs.add(name)
        if self.accept(";"):
            return N("forward", token, name=name)
        params = None
        if self.at("("):
            params = self.signature()
        if self.at(":"):
            self.fail("UNSUPPORTED_CONSTRUCT", "Les attributs de sub (:lvalue…) ne sont pas pris en charge.")
        body = self.block()
        return N("sub", token, name=name, params=params, body=body)

    def signature(self) -> list[N]:
        start = self.advance()
        if not self.signatures:
            self.fail("UNSUPPORTED_CONSTRUCT", "Prototype de sub : seules les signatures (use v5.36 ou use feature 'signatures') "
                      "sont prises en charge.", start)
        params: list[N] = []
        while not self.at(")"):
            if self.tok.kind != "var" or self.tok.extra["sigil"] not in ("$", "@"):
                self.fail("PARSE_ERROR", "Paramètre de signature attendu ($x ou @reste).")
            var = self.advance()
            default = None
            if self.accept("="):
                default = self.assignment()
            if self.at("//=") or self.at("||="):
                self.fail("UNSUPPORTED_CONSTRUCT", "Les valeurs par défaut //= et ||= de signature ne sont pas prises en charge.")
            params.append(N("param", var, name=var.value, sigil=var.extra["sigil"], default=default))
            if not self.accept(","):
                break
        self.expect(")")
        return params

    def use(self) -> N:
        token = self.advance()
        if self.tok.kind == "num" or self.tok.kind == "ident" and self.tok.value.startswith("v") and self.tok.value[1:].isdigit():
            version = self.advance().value
            if self.at("."):  # v5.36.0 read as v5 . 36…
                while self.accept(".") or self.tok.kind == "num":
                    if self.tok.kind == "num":
                        version += "." + self.advance().value
            self.expect(";")
            if token.value == "use" and version_tuple(version) >= (5, 36):
                self.signatures = True
            return N("use", token, module="", version=version, args=None, no=token.value == "no")
        if self.tok.kind != "ident":
            self.fail("PARSE_ERROR", "Nom de module attendu après use.")
        module = self.advance().value
        args = None
        if module == "constant":
            args = self.constant_args()
            self.constants.update(name.value for name, _ in args.pairs)
        elif module in ("parent", "base"):  # use parent -norequire, 'Classe';: the words, - included
            words = []
            while not self.at(";") and self.tok.kind != "eof":
                part = self.advance()
                if part.kind == "op" and part.value == "-" and self.tok.kind == "ident":
                    words.append("-" + self.advance().value)
                elif part.kind in ("str", "ident"):
                    words.append(part.value)
                elif part.kind == "words":
                    words.extend(part.value.split())
            args = N("words", token, words=words)
        elif not self.at(";"):
            args = self.expr()
        self.expect(";", f"après use {module}")
        if module == "feature" and args is not None and "signatures" in _words(args):
            self.signatures = True
        if module in ("List::Util", "POSIX", "Scalar::Util") and args is not None and token.value == "use":
            self.imported.update(_words(args))
        elif args is not None and token.value == "use" and module not in ("strict", "warnings", "feature", "lib", "utf8", "parent", "base"):
            words = [w for w in _words(args) if w.isidentifier()]
            self.constants.update(w for w in words if w.isupper())
            self.subs.update(w for w in words if not w.isupper())
        return N("use", token, module=module, version=None, args=args, no=token.value == "no")

    def constant_args(self) -> N:
        token = self.tok
        if self.at("{"):
            self.advance()
            pairs = []
            while not self.at("}"):
                name = self.expect_bareword()
                if not (self.accept("=>") or self.accept(",")):
                    self.fail("PARSE_ERROR", "=> attendu après le nom de la constante.")
                pairs.append((name, self.assignment()))
                if not self.accept(","):
                    break
            self.expect("}")
            return N("constants", token, pairs=pairs)
        name = self.expect_bareword()
        if not (self.accept("=>") or self.accept(",")):
            self.fail("PARSE_ERROR", "=> attendu après le nom de la constante.")
        value = self.expr()
        return N("constants", token, pairs=[(name, value)])

    def expect_bareword(self) -> Token:
        if self.tok.kind == "ident":
            return self.advance()
        if self.tok.kind == "str":
            return self.advance()
        self.fail("PARSE_ERROR", "Nom de constante attendu.")

    def package(self) -> N:
        token = self.advance()
        if self.tok.kind != "ident":
            self.fail("PARSE_ERROR", "Nom de paquet attendu.")
        name = self.advance().value
        if self.at("{"):
            self.fail("UNSUPPORTED_CONSTRUCT", "package NOM { … } n'est pas pris en charge : écrivez package NOM; en tête de fichier.")
        self.expect(";")
        return N("package", token, name=name)

    # -- expressions, lowest precedence first --------------------------------------------------------
    def expr(self) -> N:
        left = self.low_and()
        while self.tok.kind == "ident" and self.tok.value in ("or", "xor"):
            op = self.advance()
            if op.value == "xor":
                self.fail("UNSUPPORTED_CONSTRUCT", "xor n'est pas pris en charge.", op)
            left = N("binop", op, op="||", left=left, right=self.low_and())
        return left

    def low_and(self) -> N:
        left = self.low_not()
        while self.at_word("and"):
            op = self.advance()
            left = N("binop", op, op="&&", left=left, right=self.low_not())
        return left

    def low_not(self) -> N:
        if self.at_word("not"):
            op = self.advance()
            return N("unop", op, op="!", operand=self.low_not())
        return self.comma()

    def comma(self) -> N:
        token = self.tok
        first = self.assignment()
        if not (self.at(",") or self.at("=>")):
            return first
        items = [first]
        while self.at(",") or self.at("=>"):
            if self.at("=>"):
                self.fail("HASH_UNSUPPORTED", "Les paires clé => valeur (hachages) ne sont pas prises en charge.")
            self.advance()
            if self.ends_list():
                break
            items.append(self.assignment())
        return N("list", token, items=items)

    def ends_list(self) -> bool:
        token = self.tok
        return token.kind == "eof" or token.kind in ("op", "ident") and token.value in _LIST_END

    def assignment(self) -> N:
        left = self.ternary()
        if self.tok.kind == "op" and self.tok.value in _ASSIGN:
            op = self.advance()
            right = self.assignment()
            return N("assign", op, op=op.value, target=left, value=right)
        if self.tok.kind == "op" and self.tok.value in _BITWISE:
            self.fail("BITWISE_UNSUPPORTED", f"Les opérateurs bit à bit ({self.tok.value}) ne sont pas pris en charge.")
        return left

    def ternary(self) -> N:
        cond = self.range()
        if self.at("?"):
            token = self.advance()
            yes = self.assignment()
            self.expect(":", "dans l'opérateur ? :")
            no = self.assignment()
            return N("ternary", token, cond=cond, yes=yes, no=no)
        return cond

    def range(self) -> N:
        left = self.binary(0)
        if self.at("..") or self.at("..."):
            op = self.advance()
            if op.value == "...":
                self.fail("UNSUPPORTED_CONSTRUCT", "L'opérateur ... (bascule) n'est pas pris en charge.", op)
            return N("range", op, low=left, high=self.binary(0))
        return left

    def binary(self, level: int) -> N:
        if level == len(_LEVELS):
            return self.named_unary_level()
        left = self.binary(level + 1)
        while self.tok.kind in ("op", "ident") and self.tok.value in _LEVELS[level]:
            op = self.advance()
            right = self.binary(level + 1)
            if level >= 2 and (left.kind == "binop" and left.op in _LEVELS[level]) and op.value in ("==", "!=", "<=>", "eq", "ne", "cmp",
                                                                                                    "<", ">", "<=", ">=", "lt", "gt", "le", "ge"):
                self.fail("UNSUPPORTED_CONSTRUCT", "Les comparaisons enchaînées (a < b < c) ne sont pas prises en charge.", op)
            left = N("binop", op, op=op.value, left=left, right=right)
        if self.tok.kind == "op" and self.tok.value in ("&", "|", "^") and level == 1:
            self.fail("BITWISE_UNSUPPORTED", f"Les opérateurs bit à bit ({self.tok.value}) ne sont pas pris en charge.")
        return left

    def named_unary_level(self) -> N:
        return self.shift_level()

    def shift_level(self) -> N:
        left = self.additive()
        if self.tok.kind == "op" and self.tok.value in ("<<", ">>"):
            self.fail("BITWISE_UNSUPPORTED", f"Les décalages de bits ({self.tok.value}) ne sont pas pris en charge.")
        return left

    def additive(self) -> N:
        left = self.multiplicative()
        while self.tok.kind == "op" and self.tok.value in ("+", "-", "."):
            op = self.advance()
            left = N("binop", op, op=op.value, left=left, right=self.multiplicative())
        return left

    def multiplicative(self) -> N:
        left = self.binding()
        while self.tok.kind == "op" and self.tok.value in ("*", "/", "%", "x"):
            op = self.advance()
            left = N("binop", op, op=op.value, left=left, right=self.binding())
        return left

    def binding(self) -> N:
        left = self.unary()
        while self.at("=~") or self.at("!~"):
            op = self.advance()
            pattern = self.tok
            if pattern.kind == "regex":
                self.advance()
                left = N("match", op, target=left, pattern=pattern.value, flags=pattern.extra["flags"], negate=op.value == "!~")
            elif pattern.kind == "subst" and op.value == "=~":
                self.advance()
                left = N("subst", op, target=left, pattern=pattern.value, flags=pattern.extra["flags"],
                         replacement=pattern.extra["replacement"])
            else:
                self.fail("UNSUPPORTED_CONSTRUCT", "Après =~, seul un motif littéral (/…/ ou s/…/…/) est pris en charge.", pattern)
        return left

    def unary(self) -> N:
        token = self.tok
        if token.kind == "op":
            if token.value == "!":
                self.advance()
                return N("unop", token, op="!", operand=self.unary())
            if token.value == "-":
                self.advance()
                return N("unop", token, op="neg", operand=self.unary())
            if token.value == "+":
                self.advance()
                return self.unary()
            if token.value == "\\":
                self.fail("REFERENCE_UNSUPPORTED", "Les références (\\…) ne sont pas prises en charge.")
            if token.value == "~":
                self.fail("BITWISE_UNSUPPORTED", "L'opérateur bit à bit ~ n'est pas pris en charge.")
        return self.power()

    def power(self) -> N:
        base = self.incdec()
        if self.at("**"):
            op = self.advance()
            return N("binop", op, op="**", left=base, right=self.unary())
        return base

    def incdec(self) -> N:
        token = self.tok
        if self.at("++") or self.at("--"):
            self.advance()
            target = self.postfix()
            return N("incdec", token, op=token.value, prefix=True, target=target)
        node = self.postfix()
        if self.at("++") or self.at("--"):
            op = self.advance()
            return N("incdec", op, op=op.value, prefix=False, target=node)
        return node

    def postfix(self) -> N:
        node = self.primary()
        if self.at("->"):
            self.fail("REFERENCE_UNSUPPORTED", "Les références et les méthodes (->) ne sont pas prises en charge.")
        if self.at("[") and node.kind == "list":
            self.fail("UNSUPPORTED_CONSTRUCT", "Les tranches de liste ((…)[…]) ne sont pas prises en charge.")
        return node

    # -- terms --------------------------------------------------------------------------------------
    def primary(self) -> N:
        token = self.tok
        kind = token.kind
        if kind == "num":
            self.advance()
            return N("num", token, value=token.value, numkind=token.extra["kind"])
        if kind == "str":
            self.advance()
            return N("str", token, value=token.value)
        if kind == "interp":
            self.advance()
            return N("interp", token, parts=self.interpolate(token))
        if kind == "words":
            self.advance()
            return N("words", token, words=token.value.split())
        if kind == "var":
            return self.variable()
        if kind == "regex":
            self.advance()
            return N("match", token, target=None, pattern=token.value, flags=token.extra["flags"], negate=False)
        if kind == "subst":
            self.advance()
            return N("subst", token, target=None, pattern=token.value, flags=token.extra["flags"], replacement=token.extra["replacement"])
        if kind == "op":
            if token.value == "(":
                self.advance()
                if self.accept(")"):
                    return N("list", token, items=[], parens=True)
                inner = self.expr()
                self.expect(")")
                if inner.kind == "list":
                    inner.__dict__["parens"] = True
                    return inner
                return N("list", token, items=[inner], parens=True)
            if token.value == "[":
                self.fail("REFERENCE_UNSUPPORTED", "Les références de tableau ([…]) ne sont pas prises en charge : utilisez un tableau @t.")
            if token.value == "{":
                self.fail("HASH_UNSUPPORTED", "Les références de hachage ({…}) ne sont pas prises en charge.")
            if token.value == "<":
                self.fail("UNSUPPORTED_CONSTRUCT", "La lecture de fichiers (<…>) n'est pas prise en charge.")
            self.fail("PARSE_ERROR", f"Expression attendue, trouvé « {token.value} ».")
        if kind == "ident":
            return self.word()
        self.fail("PARSE_ERROR", "Expression attendue, trouvé la fin du fichier.")

    def variable(self) -> N:
        token = self.advance()
        sigil = token.extra["sigil"]
        name = token.value
        if sigil == "%":
            self.fail("HASH_UNSUPPORTED", f"Les hachages (%{name}) ne sont pas pris en charge.", token)
        if "::" in name:
            self.fail("UNSUPPORTED_CONSTRUCT", f"Les variables de paquet (${name}) ne sont pas prises en charge.", token)
        if sigil == "$" and self.at("["):
            self.advance()
            index = self.expr()
            self.expect("]")
            return N("elem", token, name=name, index=index)
        if sigil == "$" and self.at("{"):
            self.fail("HASH_UNSUPPORTED", f"Les éléments de hachage (${name}{{…}}) ne sont pas pris en charge.", token)
        if sigil == "@" and (self.at("[") or self.at("{")):
            self.fail("UNSUPPORTED_CONSTRUCT", f"Les tranches (@{name}[…]) ne sont pas prises en charge.", token)
        return N("var", token, sigil=sigil, name=name)

    def word(self) -> N:
        token = self.advance()
        word = token.value
        if word in ("my", "our"):
            return self.declaration(token)
        if word in _REFUSED_WORDS:
            self.fail(*_REFUSED_WORDS[word], at=token)
        if word == "sub":
            self.fail("UNSUPPORTED_CONSTRUCT", "Les subs anonymes ne sont pas prises en charge.", token)
        if word == "eval":
            if not self.at("{"):
                self.fail("UNSUPPORTED_CONSTRUCT", "eval d'une chaîne n'est pas pris en charge : seul eval { … } l'est.", token)
            return N("eval", token, body=self.block())
        if word in ("__FILE__", "__LINE__"):
            return N("magic", token, name=word)
        if word in ("STDERR", "STDOUT"):
            self.fail("UNSUPPORTED_CONSTRUCT", f"{word} n'est pris en charge que dans print {word} …, say et printf.", token)
        if word in ("if", "unless", "while", "until", "foreach", "for", "else", "elsif", "return", "last", "next"):
            self.fail("PARSE_ERROR", f"« {word} » inattendu ici.", token)
        if word in ("print", "say", "printf"):
            return self.print_call(token)
        if word in self.constants and not self.at("("):
            return N("call", token, name=word, args=[], parens=False, block=None)
        if word in BLOCK_FUNCTIONS and self.at("{") and (word in ("sort", "map", "grep") or word in self.imported):
            return self.block_call(token)
        if word in ("sort",) and self.tok.kind == "ident" and self.tok.value in self.subs:
            self.fail("UNSUPPORTED_CONSTRUCT", "sort NOM_DE_SUB … n'est pas pris en charge : écrivez sort { … } ….")
        if self.at("("):
            self.advance()
            args = [] if self.at(")") else self.items(self.expr())
            self.expect(")")
            return N("call", token, name=word, args=args, parens=True, block=None)
        if word in NAMED_UNARY:
            if self.starts_term():
                return N("call", token, name=word, args=[self.shift_level()], parens=False, block=None)
            return N("call", token, name=word, args=[], parens=False, block=None)
        if word in LIST_OPERATORS and (word not in ("first", "any", "all", "none", "sum", "sum0", "max", "min", "maxstr", "minstr",
                                                    "reduce", "uniq", "uniqnum", "shuffle", "floor", "ceil", "fmod", "pow")
                                       or word in self.imported) or word in self.subs or word in self.imported:
            if self.at("=>"):
                return N("str", token, value=word)
            args = [] if self.ends_list() or self.at(",") or self.at("=") else self.items(self.comma())
            return N("call", token, name=word, args=args, parens=False, block=None)
        if self.at("=>"):
            return N("str", token, value=word)
        if self.at("->"):
            self.fail("CLASS_UNSUPPORTED", f"Les appels de méthode de classe ({word}->…) ne sont pas pris en charge.", token)
        if word == "not":  # not in a term: the negation of what follows (my $n = not $x;)
            return N("unop", token, op="!", operand=self.assignment())
        self.fail("BAREWORD", f"Mot nu « {word} » : une sub doit être déclarée plus haut pour être appelée sans parenthèses.", token)

    def starts_term(self) -> bool:
        token = self.tok
        if token.kind in ("num", "str", "interp", "words", "var", "regex", "subst"):
            return True
        if token.kind == "ident":
            return token.value not in _LIST_END and token.value not in ("x", "lt", "gt", "le", "ge", "eq", "ne", "cmp")
        return token.value in ("(", "-", "!", "\\", "+", "[", "{")

    def items(self, node: N) -> list[N]:
        return list(node.items) if node.kind == "list" and not getattr(node, "parens", False) else [node]

    def declaration(self, token: Token) -> N:
        if self.at("("):
            self.advance()
            names: list[Token] = []
            while not self.at(")"):
                if self.tok.kind != "var":
                    if self.at_word("undef"):
                        self.fail("UNSUPPORTED_CONSTRUCT", "undef dans une liste my (…) n'est pas pris en charge.")
                    self.fail("PARSE_ERROR", "Variable attendue dans my (…).")
                names.append(self.advance())
                if not self.accept(","):
                    break
            self.expect(")")
            node = N("my", token, vars=[N("var", t, sigil=t.extra["sigil"], name=t.value) for t in names], paren=True, our=token.value == "our")
        else:
            if self.at("%") or self.at("%%"):
                self.fail("HASH_UNSUPPORTED", "Les hachages (%…) ne sont pas pris en charge.")
            if self.tok.kind != "var":
                self.fail("PARSE_ERROR", f"Variable attendue après {token.value}.")
            t = self.advance()
            node = N("my", token, vars=[N("var", t, sigil=t.extra["sigil"], name=t.value)], paren=False, our=token.value == "our")
        for var in node.vars:
            if var.sigil == "%":
                self.fail("HASH_UNSUPPORTED", f"Les hachages (%{var.name}) ne sont pas pris en charge.", var)
            if var.sigil == "$#":
                self.fail("PARSE_ERROR", "my $#x n'a pas de sens.", var)
        return node

    def print_call(self, token: Token) -> N:
        parens = self.at("(")
        if parens:
            self.advance()
        handle = None
        if self.tok.kind == "ident" and self.tok.value in ("STDERR", "STDOUT") and not (self.peek().kind == "op" and self.peek().value in (",", "(")):
            handle = self.advance().value
        elif self.at("{"):
            self.fail("UNSUPPORTED_CONSTRUCT", "print {…} (descripteur calculé) n'est pas pris en charge.")
        elif self.tok.kind == "var" and self.tok.extra["sigil"] == "$" and self.peek().kind in ("str", "interp", "var", "num"):
            self.fail("UNSUPPORTED_CONSTRUCT", "print $descripteur … (fichiers) n'est pas pris en charge.")
        if parens:
            args = [] if self.at(")") else self.items(self.expr())
            self.expect(")")
        else:
            args = [] if self.ends_list() else self.items(self.comma())
        return N("call", token, name=token.value, args=args, parens=parens, block=None, handle=handle)

    def block_call(self, token: Token) -> N:
        block_token = self.tok
        body = self.block()
        self.accept(",")
        args = [] if self.ends_list() else self.items(self.comma())
        return N("call", token, name=token.value, args=args, parens=False, block=N("blockfn", block_token, body=body))

    # -- strings ---------------------------------------------------------------------------------------
    def interpolate(self, token: Token) -> list[str | N]:
        return interpolate(token.value, token.line, token.col, self)


_SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "a": "\a", "e": "\x1b", "f": "\f", "\\": "\\", '"': '"', "$": "$", "@": "@"}


def interpolate(text: str, line: int, col: int, parser: Parser) -> list[str | N]:
    """The parts of a double-quoted string: text, and the variables Perl interpolates in it."""
    parts: list[str | N] = []
    buf: list[str] = []
    i = 0
    at = Token("interp", "", line, col)

    def flush() -> None:
        if buf:
            parts.append("".join(buf))
            buf.clear()

    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            if nxt in _SIMPLE_ESCAPES and not (nxt == "0" and i + 2 < len(text) and text[i + 2] in "01234567"):
                buf.append(_SIMPLE_ESCAPES[nxt])
                i += 2
                continue
            if nxt == "x":
                if i + 2 < len(text) and text[i + 2] == "{":
                    end = text.find("}", i + 3)
                    digits = text[i + 3:end].strip()
                    buf.append(chr(int(digits or "0", 16)))
                    i = end + 1
                else:
                    j = i + 2
                    while j < len(text) and j < i + 4 and text[j] in "0123456789abcdefABCDEF":
                        j += 1
                    buf.append(chr(int(text[i + 2:j] or "0", 16)))
                    i = j
                continue
            if nxt in "01234567":
                j = i + 1
                while j < len(text) and j < i + 4 and text[j] in "01234567":
                    j += 1
                buf.append(chr(int(text[i + 1:j], 8)))
                i = j
                continue
            if nxt in "ulULQEN":
                raise ParseFailure("UNSUPPORTED_CONSTRUCT", f"L'échappement \\{nxt} n'est pas pris en charge dans une chaîne.", line, col)
            buf.append(nxt)
            i += 2
            continue
        if char in "$@" and i + 1 < len(text):
            nxt = text[i + 1]
            name = ""
            j = i + 1
            if nxt == "{" and char == "$" or nxt == "{" and char == "@":
                end = text.find("}", j)
                inner = text[j + 1:end].strip() if end > 0 else ""
                if inner and (inner[0].isalpha() or inner[0] == "_") and all(c.isalnum() or c == "_" for c in inner):
                    name, j = inner, end + 1
                else:
                    raise ParseFailure("UNSUPPORTED_CONSTRUCT", "L'interpolation d'expressions (${…}, @{[…]}) n'est pas prise en charge.",
                                       line, col)
            elif nxt.isalpha() or nxt == "_":
                while j < len(text) and (text[j].isalnum() or text[j] == "_"):
                    j += 1
                if text.startswith("::", j) and j + 2 < len(text) and (text[j + 2].isalpha() or text[j + 2] == "_"):
                    raise ParseFailure("UNSUPPORTED_CONSTRUCT", "Les variables de paquet ($Paquet::x) ne sont pas prises en charge.", line, col)
                name = text[i + 1:j]
            elif char == "$" and nxt.isdigit():
                while j < len(text) and text[j].isdigit():
                    j += 1
                name = text[i + 1:j]
            elif char == "$" and nxt == "#" and i + 2 < len(text) and (text[i + 2].isalpha() or text[i + 2] == "_"):
                j = i + 2
                while j < len(text) and (text[j].isalnum() or text[j] == "_"):
                    j += 1
                flush()
                parts.append(N("var", at, sigil="$#", name=text[i + 2:j]))
                i = j
                continue
            elif char == "$" and nxt in "@!":
                name, j = nxt, i + 2
            if not name:
                buf.append(char)
                i += 1
                continue
            flush()
            if char == "@":
                if j < len(text) and text[j] in "[{":
                    raise ParseFailure("UNSUPPORTED_CONSTRUCT", "Les tranches interpolées (@t[…]) ne sont pas prises en charge.", line, col)
                parts.append(N("var", at, sigil="@", name=name))
                i = j
                continue
            if text.startswith("->", j) and j + 2 < len(text) and text[j + 2] in "[{":
                raise ParseFailure("REFERENCE_UNSUPPORTED", "Les références interpolées ($x->[…]) ne sont pas prises en charge.", line, col)
            if j < len(text) and text[j] == "{":
                raise ParseFailure("HASH_UNSUPPORTED", f"${name}{{…}} dans une chaîne lit un hachage : écrivez ${{{name}}} pour la variable seule.",
                                   line, col)
            if j < len(text) and text[j] == "[" and name.isidentifier():
                depth, k = 0, j
                while k < len(text):
                    if text[k] == "[":
                        depth += 1
                    elif text[k] == "]":
                        depth -= 1
                        if depth == 0:
                            break
                    k += 1
                inner = text[j + 1:k]
                try:
                    tokens, _ = tokenize(inner)
                except LexError as exc:
                    raise ParseFailure(exc.code, exc.message, line, col) from exc
                for t in tokens:
                    t.line, t.col = line, col
                sub = Parser(tokens)
                sub.subs, sub.imported = parser.subs, parser.imported
                index = sub.expr()
                if sub.tok.kind != "eof":
                    raise ParseFailure("PARSE_ERROR", "Indice interpolé mal formé.", line, col)
                parts.append(N("elem", at, name=name, index=index))
                i = k + 1
                continue
            parts.append(N("var", at, sigil="$", name=name))
            i = j
            continue
        buf.append(char)
        i += 1
    flush()
    return parts


def version_tuple(text: str) -> tuple[int, ...]:
    """`v5.36`, `5.036`, `5.010_001` -> (5, 36), (5, 36), (5, 10)."""
    text = text.replace("_", "")
    if text.startswith("v"):
        return tuple(int(p) for p in text[1:].split(".") if p.isdigit())
    whole, _, fraction = text.partition(".")
    fraction = (fraction + "000000")[:6]
    return (int(whole or "0"), int(fraction[:3]), int(fraction[3:]))


def _words(node: N) -> list[str]:
    if node.kind == "words":
        return list(node.words)
    if node.kind == "str":
        return [node.value]
    if node.kind == "list":
        return [w for item in node.items for w in _words(item)]
    return []


def parse(tokens: list[Token]) -> list[N]:
    return Parser(tokens).program()
