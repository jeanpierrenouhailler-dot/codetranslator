"""Syntax of the Ruby subset: tokens to a small tree, typed and checked later by `lower`.

Every construction outside the subset stops the parse with the code that names it, so a file is never
translated in part. Ruby decides at parse time whether a bare name is a local variable (an assignment to it
appears earlier in the method) or a method call: the parser keeps the same rule.
"""

from __future__ import annotations

from typing import Any, NoReturn

from .lexer import Token

_ASSIGN = frozenset({"=", "+=", "-=", "*=", "/=", "%=", "**="})
_REFUSED_ASSIGN = {"||=": "ou-égal (||=)", "&&=": "et-égal (&&=)", "<<=": "<<=", ">>=": ">>=", "|=": "|=", "&=": "&=", "^=": "^="}
# Binary operators, lowest precedence first (Ruby's table, without the operators the subset refuses).
_LEVELS: list[tuple[str, ...]] = [
    ("||",), ("&&",), ("<=>", "==", "===", "!=", "=~", "!~"), ("<", "<=", ">", ">="), ("|", "^"), ("&",), ("<<", ">>"), ("+", "-"),
    ("*", "/", "%"),
]
_REFUSED_KEYWORDS = {
    "class": ("CLASS_UNSUPPORTED", "Les classes ne sont pas encore prises en charge."),
    "module": ("MODULE_UNSUPPORTED", "Les modules Ruby (module … end) ne sont pas pris en charge."),
    "yield": ("BLOCK_UNSUPPORTED", "yield (méthode qui reçoit un bloc) n'est pas pris en charge."),
    "self": ("UNSUPPORTED_CONSTRUCT", "self n'est pas pris en charge."),
    "super": ("UNSUPPORTED_CONSTRUCT", "super n'est pas pris en charge."),
    "alias": ("UNSUPPORTED_CONSTRUCT", "alias n'est pas pris en charge."),
    "undef": ("UNSUPPORTED_CONSTRUCT", "undef n'est pas pris en charge."),
    "redo": ("UNSUPPORTED_CONSTRUCT", "redo n'est pas pris en charge."),
    "retry": ("UNSUPPORTED_CONSTRUCT", "retry n'est pas pris en charge."),
    "defined?": ("UNSUPPORTED_CONSTRUCT", "defined? n'est pas pris en charge."),
    "BEGIN": ("UNSUPPORTED_CONSTRUCT", "BEGIN { … } n'est pas pris en charge."),
    "END": ("UNSUPPORTED_CONSTRUCT", "END { … } n'est pas pris en charge."),
    "__method__": ("UNSUPPORTED_CONSTRUCT", "__method__ n'est pas pris en charge."),
    "__LINE__": ("UNSUPPORTED_CONSTRUCT", "__LINE__ n'est pas pris en charge."),
}
# Tokens that can start an argument of a call written without parentheses (`puts x`, `foo 1, 2`).
_ARGUMENT_START = frozenset({"int", "float", "string", "ident", "const", "words", "ivar", "gvar"})
_ARGUMENT_KEYWORDS = frozenset({"nil", "true", "false", "not", "__FILE__", "defined?", "self", "lambda"})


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
    def __init__(self, tokens: list[Token], comments: list[tuple[int, str]] | None = None) -> None:
        self.tokens, self.pos = tokens, 0
        self.comments = dict(comments or [])
        # Local variables of each open scope (method, block): a name is a variable once assigned above.
        self.scopes: list[set[str]] = [set()]
        self.no_do = 0  # inside `while c` or the arguments of a command, `do` is not a block
        self.in_definition = False
        self.depth = 0  # blocks and control structures around the current statement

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

    def at(self, value: str, kind: str | None = None) -> bool:
        token = self.tok
        return token.value == value and (kind is None and token.kind in ("op", "keyword") or token.kind == kind)

    def accept(self, value: str) -> bool:
        if self.at(value):
            self.advance()
            return True
        return False

    def expect(self, value: str, what: str = "") -> Token:
        if not self.at(value):
            self.fail("PARSE_ERROR", f"« {value} » attendu{' ' + what if what else ''}, trouvé « {self.tok.value or 'fin du fichier'} ».")
        return self.advance()

    def fail(self, code: str, message: str, at: Token | N | None = None) -> NoReturn:
        where = at or self.tok
        raise ParseFailure(code, message, where.line, where.col)

    def skip_newlines(self) -> None:
        while self.tok.kind == "nl":
            self.advance()

    def end_of_statement(self) -> bool:
        return self.tok.kind in ("nl", "eof") or self.at("end") or self.at("}") or self.at(")")

    def is_local(self, name: str) -> bool:
        return any(name in scope for scope in self.scopes)

    def declare(self, name: str) -> None:
        self.scopes[-1].add(name)

    # -- program ------------------------------------------------------------------------------
    def program(self) -> list[N]:
        body = self.statement_list(("eof",))
        if self.tok.kind != "eof":
            self.fail("PARSE_ERROR", f"« {self.tok.value} » inattendu.")
        return body

    def statements(self, stops: tuple[str, ...]) -> list[N]:
        """Statements up to one of `stops` (keywords, or "eof", or "}")."""
        self.depth += 1
        try:
            return self.statement_list(stops)
        finally:
            self.depth -= 1

    def statement_list(self, stops: tuple[str, ...]) -> list[N]:
        body: list[N] = []
        while True:
            self.skip_newlines()
            if self.tok.kind == "eof" or self.tok.kind in ("keyword", "op") and self.tok.value in stops:
                return body
            body.append(self.statement())
            if not (self.tok.kind in ("nl", "eof") or self.tok.kind in ("keyword", "op") and self.tok.value in stops):
                self.fail("PARSE_ERROR", f"Fin d'instruction attendue, trouvé « {self.tok.value} ».")

    def statement(self) -> N:
        node = self.expression_statement()
        while self.tok.kind == "keyword" and self.tok.value in ("if", "unless", "while", "until", "rescue"):
            word = self.advance()
            if word.value == "rescue":
                self.fail("RESCUE_MODIFIER_UNSUPPORTED", "Le modificateur « rescue » n'est pas pris en charge : utilisez begin … rescue … end.", word)
            test = self.expression_statement()
            if word.value in ("if", "unless"):
                if word.value == "unless":
                    test = N("not", word, value=test)
                node = N("if", word, test=test, body=[node], orelse=[], modifier=True)
            else:
                if node.kind == "begin":
                    self.fail("DO_WHILE_UNSUPPORTED", "begin … end while (boucle exécutée au moins une fois) n'est pas pris en charge.", word)
                if word.value == "until":
                    test = N("not", word, value=test)
                node = N("while", word, test=test, body=[node])
        return node

    def expression_statement(self) -> N:
        """`not` / `and` / `or`, the lowest operators, then an expression with assignments."""
        left = self.not_expression()
        while self.tok.kind == "keyword" and self.tok.value in ("and", "or"):
            word = self.advance()
            self.skip_newlines()
            right = self.not_expression()
            left = N("logical", word, op="&&" if word.value == "and" else "||", left=left, right=right)
        return left

    def not_expression(self) -> N:
        if self.at("not", "keyword"):
            word = self.advance()
            return N("not", word, value=self.not_expression())
        return self.assignment()

    # -- assignment -----------------------------------------------------------------------------
    def assignment(self) -> N:
        start = self.pos
        if self.tok.kind in ("ident", "const") and self.peek().kind == "op" and self.peek().value == ",":
            multiple = self.try_multiple_assignment()
            if multiple is not None:
                return multiple
            self.pos = start
        if self.tok.kind == "ident" and self.peek().kind == "op" and (self.peek().value in _ASSIGN or self.peek().value in _REFUSED_ASSIGN):
            name = self.advance()
            op = self.advance()
            if op.value in _REFUSED_ASSIGN:
                self.fail("UNSUPPORTED_CONSTRUCT", f"L'affectation {_REFUSED_ASSIGN[op.value]} n'est pas prise en charge.", op)
            if op.value != "=" and not self.is_local(name.value):
                self.fail("UNDEFINED_VARIABLE", f"« {name.value} » n'a pas de valeur avant « {op.value} ».", name)
            self.skip_newlines()
            value = self.assignment_value()
            self.declare(name.value)  # after the value: `x = x` reads a method x, not the variable
            return N("assign", name, target=N("var", name, name=name.value), op=op.value, value=value)
        if self.tok.kind == "const" and self.peek().kind == "op" and self.peek().value == "=":
            name = self.advance()
            self.advance()
            self.skip_newlines()
            return N("constant", name, name=name.value, value=self.assignment_value())
        if self.tok.kind == "ivar":
            self.fail("UNSUPPORTED_CONSTRUCT", f"Les variables d'instance ({self.tok.value}) ne sont pas prises en charge.")
        if self.tok.kind == "gvar" and self.tok.value not in ("$0", "$PROGRAM_NAME"):
            self.fail("GLOBAL_UNSUPPORTED", f"Les variables globales ({self.tok.value}) ne sont pas prises en charge.")
        left = self.ternary()
        if self.tok.kind == "op" and (self.tok.value in _ASSIGN or self.tok.value in _REFUSED_ASSIGN):
            op = self.advance()
            if op.value in _REFUSED_ASSIGN:
                self.fail("UNSUPPORTED_CONSTRUCT", f"L'affectation {_REFUSED_ASSIGN[op.value]} n'est pas prise en charge.", op)
            if left.kind not in ("index",):
                self.fail("PARSE_ERROR", "Cible d'affectation non prise en charge.", op)
            self.skip_newlines()
            return N("assign", op, target=left, op=op.value, value=self.assignment_value())
        return left

    def assignment_value(self) -> N:
        value = self.not_expression() if self.at("not", "keyword") else self.assignment()
        if self.at(",", "op"):
            self.fail("UNSUPPORTED_CONSTRUCT", "Affecter plusieurs valeurs à une seule variable (a = 1, 2) n'est pas pris en charge.")
        return value

    def try_multiple_assignment(self) -> N | None:
        """`a, b = b, a`: as many names as values."""
        targets: list[Token] = []
        while True:
            if self.tok.kind != "ident":
                return None
            targets.append(self.advance())
            if self.accept(","):
                continue
            break
        if not self.at("=", "op"):
            return None
        eq = self.advance()
        self.skip_newlines()
        values = [self.ternary()]
        while self.accept(","):
            self.skip_newlines()
            values.append(self.ternary())
        if len(values) != len(targets):
            self.fail("UNSUPPORTED_CONSTRUCT", "Affectation multiple avec un nombre de valeurs différent du nombre de variables : non prise en charge.", eq)
        for target in targets:
            self.declare(target.value)
        return N("multi_assign", eq, targets=[N("var", t, name=t.value) for t in targets], values=values)

    # -- expressions ------------------------------------------------------------------------------
    def ternary(self) -> N:
        test = self.range_expression()
        if self.at("?", "op"):
            mark = self.advance()
            self.skip_newlines()
            yes = self.ternary()
            self.skip_newlines()
            if not self.at(":", "op"):
                self.fail("PARSE_ERROR", "« : » attendu dans l'opérateur ternaire (avec des espaces autour).")
            self.advance()
            self.skip_newlines()
            no = self.ternary()
            return N("ternary", mark, test=test, yes=yes, no=no)
        return test

    def range_expression(self) -> N:
        left = self.binary(0)
        if self.tok.kind == "op" and self.tok.value in ("..", "..."):
            op = self.advance()
            if self.end_of_statement() or self.at(")") or self.at("]"):
                self.fail("UNSUPPORTED_CONSTRUCT", "Les intervalles sans fin (1..) ne sont pas pris en charge.", op)
            right = self.binary(0)
            return N("range", op, low=left, high=right, exclusive=op.value == "...")
        return left

    def binary(self, level: int) -> N:
        if level == len(_LEVELS):
            return self.unary_minus()
        left = self.binary(level + 1)
        while self.tok.kind == "op" and self.tok.value in _LEVELS[level]:
            if self.tok.value in ("[",):
                break
            op = self.advance()
            if op.value in ("=~", "!~", "===", "<=>"):
                self.fail("UNSUPPORTED_CONSTRUCT", f"L'opérateur {op.value} n'est pas pris en charge.", op)
            if op.value in ("|", "^", "&", ">>"):
                self.fail("UNSUPPORTED_CONSTRUCT", f"L'opérateur {op.value} n'est pas pris en charge.", op)
            self.skip_newlines()
            right = self.binary(level + 1)
            if op.value in ("&&", "||"):
                left = N("logical", op, op=op.value, left=left, right=right)
            elif op.value == "<<":
                left = N("append", op, target=left, value=right)
            else:
                left = N("binary", op, op=op.value, left=left, right=right)
        return left

    def unary_minus(self) -> N:
        if self.at("-", "op") and self.peek().kind in ("int", "float") and not self.peek().space:
            # -2 is a literal (-2.abs is 2), but -2 ** 2 is -(2 ** 2) in Ruby.
            minus = self.advance()
            number = self.advance()
            if self.at("**", "op"):
                return N("neg", minus, value=self.power(N("number", number, value=number, negative=False)))
            return self.power(self.postfix(N("number", minus, value=number, negative=True)))
        if self.at("-", "op"):
            minus = self.advance()
            return N("neg", minus, value=self.unary_minus())
        return self.power(self.unary())

    def power(self, base: N) -> N:
        if self.at("**", "op"):
            op = self.advance()
            self.skip_newlines()
            exponent = self.unary_minus()  # right associative; the exponent may be negative
            return N("binary", op, op="**", left=base, right=exponent)
        return base

    def unary(self) -> N:
        if self.at("!", "op"):
            bang = self.advance()
            return N("not", bang, value=self.unary())
        if self.at("+", "op"):
            self.advance()
            return self.unary()
        if self.at("~", "op") or self.at("&", "op") or self.at("*", "op") or self.at("**", "op"):
            self.fail("UNSUPPORTED_CONSTRUCT", f"L'opérateur unaire {self.tok.value} (ou l'éclatement *args) n'est pas pris en charge.")
        return self.postfix(self.primary())

    def postfix(self, node: N) -> N:
        while True:
            if self.at(".", "op") or self.at("&.", "op"):
                dot = self.advance()
                if dot.value == "&.":
                    self.fail("UNSUPPORTED_CONSTRUCT", "L'appel sûr &. n'est pas pris en charge.", dot)
                self.skip_newlines()
                name = self.advance()
                if name.kind not in ("ident", "const", "keyword"):
                    self.fail("PARSE_ERROR", "Nom de méthode attendu après « . ».", name)
                if name.value == "call" or self.at("(", "op") and name.value == "":
                    self.fail("UNSUPPORTED_CONSTRUCT", "Les objets appelables (.call, .()) ne sont pas pris en charge.", name)
                if self.at("=", "op") and not self.peek().value == "=":
                    self.fail("UNSUPPORTED_CONSTRUCT", f"L'affectation par méthode (objet.{name.value} = …) n'est pas prise en charge.", name)
                node = self.call_rest(node, name)
            elif self.at("::", "op"):
                colons = self.advance()
                name = self.advance()
                if name.kind != "const" or self.at("(", "op"):
                    self.fail("UNSUPPORTED_CONSTRUCT", "Seules les constantes (Math::PI) sont prises en charge après « :: ».", colons)
                node = N("scoped", colons, scope=node, name=name.value)
            elif self.at("[", "op") and not self.tok.space:
                bracket = self.advance()
                self.skip_newlines()
                args = self.call_arguments("]")
                if len(args) != 1:
                    self.fail("UNSUPPORTED_CONSTRUCT", "L'accès à plusieurs indices (a[i, n]) n'est pas pris en charge.", bracket)
                node = N("index", bracket, target=node, index=args[0])
            else:
                return node

    def call_rest(self, receiver: N | None, name: Token) -> N:
        """After the name of a method: (arguments), arguments without parentheses, a block."""
        args: list[N] = []
        parens = False
        if self.at("(", "op") and not self.tok.space:
            self.advance()
            self.skip_newlines()
            args = self.call_arguments(")")
            parens = True
        elif self.command_argument_follows(name):
            self.no_do += 1
            try:
                args = self.command_arguments()
            finally:
                self.no_do -= 1
        block = self.block() if parens or not args else None
        if block is None and args and not parens and self.at("do", "keyword") and not self.no_do:
            block = self.block()
        return N("call", name, receiver=receiver, name=name.value, args=args, block=block, parens=parens)

    def command_argument_follows(self, name: Token) -> bool:
        token = self.tok
        if not token.space or token.kind == "nl":
            return False
        if token.kind in _ARGUMENT_START or token.kind == "keyword" and token.value in _ARGUMENT_KEYWORDS:
            return not (token.kind == "keyword" and token.value in ("do", "then", "and", "or", "if", "unless", "while", "until", "rescue", "end"))
        if token.kind == "op":
            following = self.peek()
            if token.value in ("-", "*", "&", "::", ":") and not following.space and following.kind != "nl":
                return True  # foo -1
            if token.value in ("[", "(", "!", "->"):
                return True
        return False

    def call_arguments(self, close: str) -> list[N]:
        args: list[N] = []
        while not self.at(close, "op"):
            if self.at("*", "op") or self.at("&", "op") or self.at("**", "op"):
                self.fail("UNSUPPORTED_CONSTRUCT", "Les arguments éclatés (*a, **h, &b) ne sont pas pris en charge.")
            args.append(self.argument())
            self.skip_newlines()
            if not self.accept(","):
                break
            self.skip_newlines()
        self.skip_newlines()
        self.expect(close)
        return args

    def argument(self) -> N:
        node = self.not_expression() if self.at("not", "keyword") else self.assignment()
        if self.at("=>", "op"):
            self.fail("HASH_UNSUPPORTED", "Les hachages et arguments nommés (clé => valeur) ne sont pas pris en charge.")
        return node

    def command_arguments(self) -> list[N]:
        args = [self.argument()]
        while self.at(",", "op"):
            self.advance()
            self.skip_newlines()
            args.append(self.argument())
        return args

    def block(self) -> N | None:
        if self.at("{", "op"):
            opening = self.advance()
            params = self.block_params()
            self.scopes.append(set(params))
            try:
                body = self.statements(("}",))
            finally:
                self.scopes.pop()
            self.expect("}")
            return N("block", opening, params=params, body=body)
        if self.at("do", "keyword") and not self.no_do:
            opening = self.advance()
            params = self.block_params()
            self.scopes.append(set(params))
            try:
                body = self.statements(("end",))
            finally:
                self.scopes.pop()
            self.expect("end")
            return N("block", opening, params=params, body=body)
        return None

    def block_params(self) -> list[str]:
        self.skip_newlines() if not self.at("|", "op") else None
        if not self.at("|", "op"):
            return []
        self.advance()
        names = []
        while not self.at("|", "op"):
            token = self.advance()
            if token.kind != "ident":
                self.fail("UNSUPPORTED_CONSTRUCT", "Paramètres de bloc : seuls des noms simples sont pris en charge (|x, i|).", token)
            names.append(token.value)
            if not self.accept(","):
                break
        self.expect("|")
        return names

    # -- primary -------------------------------------------------------------------------------
    def primary(self) -> N:
        token = self.tok
        kind, value = token.kind, token.value
        if kind in ("int", "float"):
            self.advance()
            return N("number", token, value=token, negative=False)
        if kind == "string":
            self.advance()
            parts: list[N | str] = []
            for part in token.parts:
                parts.append(part if isinstance(part, str) else self.interpolation(part))
            node = N("string", token, parts=parts)
            while self.tok.kind == "string" and self.tok.space:  # "a" "b": adjacent literals are joined
                more = self.advance()
                node.parts.extend(p if isinstance(p, str) else self.interpolation(p) for p in more.parts)
            return node
        if kind == "words":
            self.advance()
            return N("array", token, items=[N("string", token, parts=[w]) for w in token.parts])
        if kind == "ident":
            self.advance()
            if self.is_local(value) and not (self.at("(", "op") and not self.tok.space):
                return N("var", token, name=value)
            return self.call_rest(None, token)
        if kind == "const":
            self.advance()
            if self.at("(", "op") and not self.tok.space:
                return self.call_rest(None, token)
            return N("const", token, name=value)
        if kind == "gvar":
            self.advance()
            return N("gvar", token, name=value)
        if kind == "ivar":
            self.fail("UNSUPPORTED_CONSTRUCT", f"Les variables d'instance ({value}) ne sont pas prises en charge.")
        if kind == "op":
            if value == "(":
                self.advance()
                self.skip_newlines()
                if self.at(")", "op"):
                    self.fail("PARSE_ERROR", "Parenthèses vides.")
                inner = self.statement()
                self.skip_newlines()
                if not self.at(")", "op"):
                    self.fail("UNSUPPORTED_CONSTRUCT", "Plusieurs instructions entre parenthèses ne sont pas prises en charge.")
                self.advance()
                return N("paren", token, value=inner)
            if value == "[":
                self.advance()
                self.skip_newlines()
                return N("array", token, items=self.call_arguments("]"))
            if value == "{":
                self.fail("HASH_UNSUPPORTED", "Les hachages ({…}) ne sont pas encore pris en charge.")
            if value == "->":
                self.fail("LAMBDA_UNSUPPORTED", "Les lambdas (->) ne sont pas prises en charge.")
            if value == "::":
                self.fail("UNSUPPORTED_CONSTRUCT", "« :: » en tête d'expression n'est pas pris en charge.")
            self.fail("PARSE_ERROR", f"« {value} » inattendu.")
        if kind == "keyword":
            if value in ("nil", "true", "false"):
                self.advance()
                return N(value, token)
            if value == "__FILE__":
                self.advance()
                return N("file", token)
            if value == "def":
                return self.definition()
            if value == "if" or value == "unless":
                return self.if_expression()
            if value in ("while", "until"):
                return self.while_loop()
            if value == "for":
                return self.for_loop()
            if value == "case":
                return self.case_expression()
            if value == "begin":
                return self.begin_block()
            if value == "return":
                return self.jump("return")
            if value in ("break", "next"):
                return self.jump(value)
            if value == "then":
                self.fail("PARSE_ERROR", "« then » inattendu.")
            if value in _REFUSED_KEYWORDS:
                code, message = _REFUSED_KEYWORDS[value]
                self.fail(code, message)
            self.fail("PARSE_ERROR", f"« {value} » inattendu.")
        if kind == "nl":
            self.fail("PARSE_ERROR", "Expression attendue avant la fin de la ligne.")
        self.fail("PARSE_ERROR", "Fin du fichier inattendue." if kind == "eof" else f"« {value} » inattendu.")

    def interpolation(self, tokens: list[Token]) -> N:
        inner = Parser([*tokens, Token("nl", "\n", tokens[-1].line, tokens[-1].col, True), Token("eof", "", tokens[-1].line, tokens[-1].col)])
        inner.scopes = self.scopes
        body = inner.statements(("eof",))
        if len(body) != 1:
            self.fail("UNSUPPORTED_CONSTRUCT", "Une interpolation #{…} doit contenir une seule expression.", tokens[0])
        return body[0]

    def jump(self, word: str) -> N:
        token = self.advance()
        values: list[N] = []
        if not self.end_of_statement() and not (self.tok.kind == "keyword" and self.tok.value in ("if", "unless", "while", "until")):
            if word != "return":
                self.fail("UNSUPPORTED_CONSTRUCT", f"« {word} » avec une valeur n'est pas pris en charge.", token)
            values = self.command_arguments()
        return N(word, token, values=values)

    # -- definitions -----------------------------------------------------------------------------
    def definition(self) -> N:
        word = self.advance()
        if self.in_definition:
            self.fail("NESTED_DEF_UNSUPPORTED", "Une méthode définie dans une autre méthode ou un bloc n'est pas prise en charge.", word)
        name = self.advance()
        if name.kind == "keyword" and name.value == "self" or self.at(".", "op"):
            self.fail("CLASS_UNSUPPORTED", "Les méthodes de classe (def self.x) ne sont pas prises en charge.", name)
        if name.kind not in ("ident", "const", "keyword") or name.kind == "op":
            self.fail("UNSUPPORTED_CONSTRUCT", f"Méthode « {name.value} » : seuls les noms simples sont pris en charge (pas les opérateurs).", name)
        if self.at("=", "op") and not self.tok.space:
            self.fail("UNSUPPORTED_CONSTRUCT", "Les méthodes d'affectation (def x=) ne sont pas prises en charge.", name)
        params: list[N] = []
        outer, self.scopes = self.scopes, [set()]  # a method does not see the variables around it
        if self.depth:
            self.fail("NESTED_DEF_UNSUPPORTED", "Une méthode définie dans un bloc ou une structure de contrôle n'est pas prise en charge.", word)
        self.in_definition = True
        try:
            if self.at("(", "op"):
                self.advance()
                self.skip_newlines()
                while not self.at(")", "op"):
                    params.append(self.parameter())
                    self.skip_newlines()
                    if not self.accept(","):
                        break
                    self.skip_newlines()
                self.expect(")")
            elif self.tok.kind == "ident":
                while True:
                    params.append(self.parameter())
                    if not self.accept(","):
                        break
            if self.at("=", "op"):
                self.fail("UNSUPPORTED_CONSTRUCT", "Les méthodes d'une seule expression (def f = …) ne sont pas prises en charge.")
            self.depth -= 1  # the body of the method is its own top level
            try:
                body, rescue = self.body_with_rescue()
            finally:
                self.depth += 1
            end = self.expect("end", "pour fermer la méthode")
        finally:
            self.scopes = outer
            self.in_definition = False
        doc = self.doc_comment(word.line)
        return N("def", word, name=name.value, params=params, body=body, rescue=rescue, doc=doc, end_line=end.line)

    def parameter(self) -> N:
        token = self.tok
        if token.kind == "op" and token.value in ("*", "**", "&"):
            self.fail("UNSUPPORTED_CONSTRUCT", "Les paramètres *args, **options et &bloc ne sont pas pris en charge.")
        if token.kind != "ident":
            self.fail("PARSE_ERROR", "Nom de paramètre attendu.")
        self.advance()
        if self.at(":", "op") or self.tok.kind == "op" and self.tok.value == ":":
            self.fail("UNSUPPORTED_CONSTRUCT", "Les paramètres nommés (nom:) ne sont pas pris en charge.")
        default = None
        if self.accept("="):
            default = self.ternary()
        self.declare(token.value)
        return N("param", token, name=token.value, default=default)

    def doc_comment(self, line: int) -> list[str]:
        """The comment lines right above a definition."""
        lines: list[str] = []
        current = line - 1
        while current in self.comments:
            lines.insert(0, self.comments[current])
            current -= 1
        return lines

    def body_with_rescue(self) -> tuple[list[N], N | None]:
        body = self.statements(("end", "rescue", "ensure", "else"))
        if self.at("rescue") or self.at("ensure") or self.at("else"):
            return body, self.rescue_clauses(body)
        return body, None

    def rescue_clauses(self, body: list[N]) -> N:
        start = self.tok
        rescues: list[N] = []
        while self.at("rescue", "keyword"):
            word = self.advance()
            classes: list[str] = []
            variable = None
            while self.tok.kind == "const":
                const = self.advance()
                name = const.value
                while self.at("::", "op"):
                    self.advance()
                    name += "::" + self.advance().value
                classes.append(name)
                if not self.accept(","):
                    break
            if self.accept("=>"):
                target = self.advance()
                if target.kind != "ident":
                    self.fail("PARSE_ERROR", "Nom de variable attendu après « => ».", target)
                variable = target.value
                self.declare(variable)
            self.accept("then")
            handler = self.statements(("end", "rescue", "ensure", "else"))
            rescues.append(N("rescue", word, classes=classes, variable=variable, body=handler))
        orelse = None
        if self.at("else", "keyword"):
            word = self.advance()
            if not rescues:
                self.fail("PARSE_ERROR", "« else » sans « rescue ».", word)
            orelse = self.statements(("end", "ensure"))
        ensure = None
        if self.at("ensure", "keyword"):
            self.advance()
            ensure = self.statements(("end",))
        return N("begin", start, body=body, rescues=rescues, orelse=orelse, ensure=ensure)

    def begin_block(self) -> N:
        word = self.advance()
        body = self.statements(("end", "rescue", "ensure", "else"))
        node = self.rescue_clauses(body) if not self.at("end", "keyword") else N("begin", word, body=body, rescues=[], orelse=None, ensure=None)
        self.expect("end", "pour fermer begin")
        node.line, node.col = word.line, word.col
        return node

    # -- control ----------------------------------------------------------------------------------
    def condition_head(self) -> N:
        self.no_do += 1
        try:
            test = self.expression_statement()
        finally:
            self.no_do -= 1
        return test

    def if_expression(self) -> N:
        word = self.advance()
        test = self.condition_head()
        if word.value == "unless":
            test = N("not", word, value=test)
        self.accept("then")
        body = self.statements(("elsif", "else", "end"))
        orelse: list[N] = []
        if self.at("elsif", "keyword"):
            if word.value == "unless":
                self.fail("PARSE_ERROR", "« elsif » après « unless » n'existe pas en Ruby.")
            orelse = [self.if_expression_tail()]
        elif self.at("else", "keyword"):
            self.advance()
            orelse = self.statements(("end",))
            self.expect("end", "pour fermer if")
        else:
            self.expect("end", "pour fermer if")
        return N("if", word, test=test, body=body, orelse=orelse, modifier=False)

    def if_expression_tail(self) -> N:
        word = self.advance()  # elsif
        test = self.condition_head()
        self.accept("then")
        body = self.statements(("elsif", "else", "end"))
        orelse: list[N] = []
        if self.at("elsif", "keyword"):
            orelse = [self.if_expression_tail()]
        elif self.at("else", "keyword"):
            self.advance()
            orelse = self.statements(("end",))
            self.expect("end", "pour fermer if")
        else:
            self.expect("end", "pour fermer if")
        return N("if", word, test=test, body=body, orelse=orelse, modifier=False)

    def while_loop(self) -> N:
        word = self.advance()
        test = self.condition_head()
        if word.value == "until":
            test = N("not", word, value=test)
        self.accept("do")
        body = self.statements(("end",))
        self.expect("end", "pour fermer la boucle")
        return N("while", word, test=test, body=body)

    def for_loop(self) -> N:
        word = self.advance()
        names = [self.advance()]
        while self.accept(","):
            names.append(self.advance())
        if any(n.kind != "ident" for n in names) or len(names) != 1:
            self.fail("UNSUPPORTED_CONSTRUCT", "Boucle for : une seule variable simple est prise en charge.", word)
        self.expect("in")
        iterable = self.condition_head()
        self.accept("do")
        self.declare(names[0].value)
        body = self.statements(("end",))
        self.expect("end", "pour fermer la boucle for")
        return N("for", word, name=names[0].value, iterable=iterable, body=body)

    def case_expression(self) -> N:
        word = self.advance()
        subject = None if self.tok.kind == "nl" else self.expression_statement()
        self.skip_newlines()
        whens: list[tuple[list[N], list[N]]] = []
        while self.at("when", "keyword"):
            self.advance()
            values = [self.ternary()]
            while self.accept(","):
                self.skip_newlines()
                values.append(self.ternary())
            self.accept("then")
            whens.append((values, self.statements(("when", "else", "end"))))
        if self.at("in", "keyword"):
            self.fail("PATTERN_MATCHING_UNSUPPORTED", "Le filtrage par motif (case … in) n'est pas pris en charge.")
        if not whens:
            self.fail("PARSE_ERROR", "« when » attendu après « case ».", word)
        orelse = None
        if self.accept("else"):
            orelse = self.statements(("end",))
        self.expect("end", "pour fermer case")
        return N("case", word, subject=subject, whens=whens, orelse=orelse)


def parse(tokens: list[Token], comments: list[tuple[int, str]]) -> list[N]:
    return Parser(tokens, comments).program()
