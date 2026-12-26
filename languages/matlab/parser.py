"""Syntax of the MATLAB subset: tokens to a small tree, checked and lowered later by `lower`.

Precedences, from the loosest: ||, &&, |, &, comparisons, :, + -, * / \\ .* ./ .\\, unary + - ~, ^ .^ (which bind
tighter than a unary sign: -2^2 is -4), then the postfix ' .' ( ) { } and .field. A file is either a function file (it
starts with `function`: its first function is the one other files call, by the name of the file) or a script.
"""

from __future__ import annotations

from typing import Any

from .lexer import Token

_LEVELS: list[tuple[str, ...]] = [
    ("||",),
    ("&&",),
    ("|",),
    ("&",),
    ("==", "~=", "<", "<=", ">", ">="),
]
_ADD = ("+", "-")
_MUL = ("*", "/", "\\", ".*", "./", ".\\")
_POW = ("^", ".^")
_BLOCKS = frozenset({"if", "for", "while", "switch", "try", "parfor", "function", "spmd"})


class ParseFailure(Exception):
    def __init__(self, code: str, message: str, line: int, col: int) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col = code, message, line, col


class N:
    """A node of the tree: `kind`, its position, and the fields of that kind."""

    show: bool  # a statement: whether its value is displayed (no semicolon)

    def __init__(self, kind: str, at: Token | N, **fields: Any) -> None:
        self.kind = kind
        self.line: int = at.line
        self.col: int = at.col
        self.__dict__.update(fields)

    def __getattr__(self, name: str) -> Any:  # fields differ by kind
        raise AttributeError(name)

    def __repr__(self) -> str:
        fields = {k: v for k, v in self.__dict__.items() if k not in ("kind", "line", "col")}
        return f"N({self.kind}, {fields})"


class Function:
    """function [outs] = name(params) … end"""

    def __init__(self, name: str, params: list[str], outputs: list[str], body: list[N], at: Token) -> None:
        self.name, self.params, self.outputs, self.body = name, params, outputs, body
        self.line, self.col = at.line, at.col


class File:
    def __init__(self, functions: list[Function], script: list[N] | None) -> None:
        self.functions = functions
        self.script = script  # None for a function file


class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.i = 0
        self.ended_functions = False

    # -- tokens ---------------------------------------------------------------------------------------
    @property
    def tok(self) -> Token:
        return self.tokens[self.i]

    def peek(self, offset: int = 1) -> Token:
        return self.tokens[min(self.i + offset, len(self.tokens) - 1)]

    def next(self) -> Token:
        token = self.tokens[self.i]
        self.i = min(self.i + 1, len(self.tokens) - 1)
        return token

    def fail(self, message: str, at: Token | N | None = None, code: str = "SYNTAX_ERROR") -> ParseFailure:
        at = at or self.tok
        return ParseFailure(code, message, at.line, at.col)

    def is_op(self, *values: str) -> bool:
        return self.tok.kind == "op" and self.tok.value in values

    def is_kw(self, *values: str) -> bool:
        return self.tok.kind == "kw" and self.tok.value in values

    def expect_op(self, value: str) -> Token:
        if not self.is_op(value):
            raise self.fail(f"« {value} » attendu, trouvé « {self.tok.value or 'fin du fichier'} ».")
        return self.next()

    def skip_separators(self) -> None:
        while self.tok.kind == "nl" or self.is_op(";", ","):
            self.next()

    # -- files ----------------------------------------------------------------------------------------
    def file(self) -> File:
        self.skip_separators()
        self.ended_functions = self.functions_use_end()
        if self.is_kw("function"):
            functions = []
            while self.is_kw("function"):
                functions.append(self.function())
                self.skip_separators()
            if self.tok.kind != "eof":
                raise self.fail("Instruction après les fonctions d'un fichier de fonctions.")
            return File(functions, None)
        body = self.statements(("eof", "function"))
        if self.is_kw("function"):
            raise self.fail("Fonction définie dans un script : Octave veut ses fonctions avant leur appel, MATLAB à la fin du fichier ; "
                            "un tel script ne tourne pas sur les deux.", code="SCRIPT_FUNCTIONS")
        return File([], body)

    def functions_use_end(self) -> bool:
        """Whether the functions of the file end with `end`: as many `end` as blocks, functions included."""
        blocks = sum(1 for t in self.tokens if t.kind == "kw" and t.value in _BLOCKS)
        ends = sum(1 for t in self.tokens if t.kind == "kw" and t.value == "end")
        return ends == blocks

    def function(self) -> Function:
        start = self.next()  # function
        outputs: list[str] = []
        if self.is_op("["):
            self.next()
            while not self.is_op("]"):
                if self.tok.kind != "name":
                    raise self.fail("Nom de sortie attendu.")
                outputs.append(self.next().value)
                if self.is_op(","):
                    self.next()
            self.next()
            self.expect_op("=")
        elif self.tok.kind == "name" and self.peek().kind == "op" and self.peek().value == "=":
            outputs.append(self.next().value)
            self.next()
        if self.tok.kind != "name":
            raise self.fail("Nom de fonction attendu.")
        name_token = self.next()
        name = name_token.value
        if self.is_op("."):
            raise self.fail("Méthode de classe (function a.b) : non prise en charge.", code="CLASS_UNSUPPORTED")
        params: list[str] = []
        if self.is_op("("):
            self.next()
            while not self.is_op(")"):
                if self.is_op("~"):
                    raise self.fail("Paramètre ignoré (~) : non pris en charge.", code="UNSUPPORTED_CONSTRUCT")
                if self.tok.kind != "name":
                    raise self.fail("Nom de paramètre attendu.")
                params.append(self.next().value)
                if self.is_op(","):
                    self.next()
                elif not self.is_op(")"):
                    raise self.fail("« , » ou « ) » attendu dans les paramètres.")
            self.next()
        if self.is_kw("arguments"):
            raise self.fail("Bloc arguments : non pris en charge.", code="UNSUPPORTED_CONSTRUCT")
        body = self.statements(("end", "function", "eof"))
        if self.is_kw("function"):
            if self.ended_functions:
                raise self.fail("Fonction imbriquée dans une autre : non prise en charge.", code="NESTED_FUNCTION")
        elif self.is_kw("end"):
            if not self.ended_functions:
                raise self.fail("« end » inattendu.")
            self.next()
        return Function(name, params, outputs, body, start)

    # -- statements -----------------------------------------------------------------------------------
    def statements(self, stops: tuple[str, ...]) -> list[N]:
        out: list[N] = []
        while True:
            self.skip_separators()
            if self.tok.kind == "eof" or (self.tok.kind == "kw" and self.tok.value in stops):
                return out
            out.append(self.statement())

    def end_statement(self, node: N) -> N:
        """The separator after a statement: ; hides its value, a comma or a newline shows it."""
        if self.is_op(";"):
            self.next()
            node.show = False
        elif self.is_op(",") or self.tok.kind in ("nl", "eof"):
            if self.is_op(","):
                self.next()
            node.show = True
        elif self.tok.kind == "kw" and self.tok.value in ("end", "else", "elseif", "case", "otherwise", "catch"):
            node.show = True  # if x, y = 1, end
        else:
            raise self.fail(f"Fin d'instruction attendue, trouvé « {self.tok.value} ».")
        return node

    def statement(self) -> N:
        tok = self.tok
        if tok.kind == "kw":
            word = tok.value
            if word == "if":
                return self.if_statement()
            if word in ("for", "parfor"):
                if word == "parfor":
                    raise self.fail("parfor : boucle parallèle, non prise en charge.", code="UNSUPPORTED_CONSTRUCT")
                return self.for_statement()
            if word == "while":
                self.next()
                cond = self.expr()
                body = self.statements(("end",))
                self.expect_kw("end")
                return N("while", tok, cond=cond, body=body)
            if word == "switch":
                return self.switch_statement()
            if word == "try":
                return self.try_statement()
            if word in ("break", "continue", "return"):
                self.next()
                return self.end_statement(N(word, tok))
            if word in ("global", "persistent"):
                raise self.fail(f"Variable {word} : non prise en charge (passez la valeur en paramètre).", code="GLOBAL_UNSUPPORTED")
            if word == "classdef":
                raise self.fail("classdef : les classes ne sont pas prises en charge.", code="CLASS_UNSUPPORTED")
            if word == "spmd":
                raise self.fail("spmd : non pris en charge.", code="UNSUPPORTED_CONSTRUCT")
            if word == "function":
                raise self.fail("Fonction inattendue ici.", code="NESTED_FUNCTION")
            raise self.fail(f"« {word} » inattendu.")
        if tok.kind == "name" and self.command_syntax():
            raise self.fail(f"Syntaxe de commande ({tok.value} suivi d'un mot) : écrivez l'appel avec des parenthèses, "
                            f"par exemple {tok.value}('…').", code="COMMAND_SYNTAX")
        if self.is_op("["):
            targets = self.multi_targets()
            if targets is not None:
                value = self.expr()
                return self.end_statement(N("multi", tok, targets=targets, value=value))
        start = self.i
        first = self.expr()
        if self.is_op("="):
            if not self.assignable(first):
                raise self.fail("Affectation à une expression qui n'est pas une variable.", first)
            self.next()
            value = self.expr()
            return self.end_statement(N("assign", tok, target=first, value=value))
        del start
        return self.end_statement(N("expr", tok, value=first))

    def expect_kw(self, word: str) -> Token:
        if not self.is_kw(word):
            raise self.fail(f"« {word} » attendu, trouvé « {self.tok.value or 'fin du fichier'} ».")
        return self.next()

    def command_syntax(self) -> bool:
        """`hold on`, `format long`, `disp hello`: a name, a space, then a word that is not an operator."""
        after = self.peek()
        if not after.space or after.kind in ("nl", "eof"):
            return False
        if after.kind in ("name", "num", "kw", "endidx") or (after.kind == "str"):
            return True
        if after.kind == "op" and after.value in ("+", "-"):
            following = self.peek(2)
            return not following.space and following.kind not in ("nl", "eof")  # x -1: the command syntax for MATLAB
        return False

    def assignable(self, node: N) -> bool:
        while node.kind in ("index", "cellindex", "field", "dynfield"):
            node = node.base
        return node.kind == "name"

    def multi_targets(self) -> list[N | None] | None:
        """[a, b] = …, [~, i] = …: the targets, or None when the [ starts an expression."""
        depth = 0
        j = self.i
        while True:
            t = self.tokens[j]
            if t.kind == "op" and t.value in ("[", "(", "{"):
                depth += 1
            elif t.kind == "op" and t.value in ("]", ")", "}"):
                depth -= 1
                if depth == 0:
                    break
            elif t.kind in ("nl", "eof"):
                return None
            j += 1
        after = self.tokens[j + 1]
        if not (after.kind == "op" and after.value == "="):
            return None
        self.next()  # [
        targets: list[N | None] = []
        while not self.is_op("]"):
            if self.is_op("~"):
                targets.append(None)
                self.next()
            else:
                target = self.postfix(self.primary())
                if not self.assignable(target):
                    raise self.fail("Cible d'affectation multiple : une variable attendue.", target)
                targets.append(target)
            if self.is_op(","):
                self.next()
            elif not self.is_op("]"):
                raise self.fail("« , » attendu entre les cibles d'une affectation multiple.")
        self.next()  # ]
        self.expect_op("=")
        return targets

    def if_statement(self) -> N:
        tok = self.next()
        branches = []
        cond = self.expr()
        body = self.statements(("elseif", "else", "end"))
        branches.append((cond, body))
        otherwise: list[N] | None = None
        while True:
            if self.is_kw("elseif"):
                self.next()
                cond = self.expr()
                body = self.statements(("elseif", "else", "end"))
                branches.append((cond, body))
            elif self.is_kw("else"):
                self.next()
                otherwise = self.statements(("end",))
            else:
                break
        self.expect_kw("end")
        return N("if", tok, branches=branches, otherwise=otherwise)

    def for_statement(self) -> N:
        tok = self.next()
        paren = self.is_op("(")
        if paren:
            self.next()
        if self.tok.kind != "name":
            raise self.fail("Variable de boucle attendue après for.")
        var = self.next().value
        self.expect_op("=")
        iterable = self.expr()
        if paren:
            self.expect_op(")")
        body = self.statements(("end",))
        self.expect_kw("end")
        return N("for", tok, var=var, iterable=iterable, body=body)

    def switch_statement(self) -> N:
        tok = self.next()
        subject = self.expr()
        cases: list[tuple[N, list[N]]] = []
        otherwise: list[N] | None = None
        self.skip_separators()
        while self.is_kw("case"):
            self.next()
            value = self.expr()
            body = self.statements(("case", "otherwise", "end"))
            cases.append((value, body))
        if self.is_kw("otherwise"):
            self.next()
            otherwise = self.statements(("end",))
        self.expect_kw("end")
        return N("switch", tok, subject=subject, cases=cases, otherwise=otherwise)

    def try_statement(self) -> N:
        tok = self.next()
        body = self.statements(("catch", "end"))
        binding = None
        handler: list[N] = []
        if self.is_kw("catch"):
            catch = self.next()
            if self.tok.kind == "name" and self.tok.line == catch.line and not (self.peek().kind == "op" and self.peek().value in ("(", "=", ".")):
                binding = self.next().value
            handler = self.statements(("end",))
        self.expect_kw("end")
        return N("try", tok, body=body, binding=binding, handler=handler)

    # -- expressions ----------------------------------------------------------------------------------
    def expr(self) -> N:
        return self.binary(0)

    def binary(self, level: int) -> N:
        if level == len(_LEVELS):
            return self.range_expr()
        left = self.binary(level + 1)
        while self.tok.kind == "op" and self.tok.value in _LEVELS[level]:
            op = self.next()
            right = self.binary(level + 1)
            left = N("binop", op, op=op.value, left=left, right=right)
        return left

    def range_expr(self) -> N:
        first = self.additive()
        if not self.is_op(":"):
            return first
        tok = self.next()
        second = self.additive()
        if self.is_op(":"):
            self.next()
            third = self.additive()
            return N("range", tok, start=first, step=second, stop=third)
        return N("range", tok, start=first, step=None, stop=second)

    def additive(self) -> N:
        left = self.multiplicative()
        while self.tok.kind == "op" and self.tok.value in _ADD:
            op = self.next()
            right = self.multiplicative()
            left = N("binop", op, op=op.value, left=left, right=right)
        return left

    def multiplicative(self) -> N:
        left = self.unary()
        while self.tok.kind == "op" and self.tok.value in _MUL:
            op = self.next()
            right = self.unary()
            left = N("binop", op, op=op.value, left=left, right=right)
        return left

    def unary(self) -> N:
        if self.tok.kind == "op" and self.tok.value in ("+", "-", "~"):
            op = self.next()
            operand = self.unary()
            return N("unop", op, op=op.value, operand=operand)
        return self.power()

    def power(self) -> N:
        left = self.postfix(self.primary())
        while self.tok.kind == "op" and self.tok.value in _POW:
            op = self.next()
            if self.tok.kind == "op" and self.tok.value in ("+", "-", "~"):  # 2^-1
                sign = self.next()
                right = N("unop", sign, op=sign.value, operand=self.power_operand())
            else:
                right = self.power_operand()
            left = N("binop", op, op=op.value, left=left, right=right)
        return left

    def power_operand(self) -> N:
        if self.tok.kind == "op" and self.tok.value in ("+", "-", "~"):
            sign = self.next()
            return N("unop", sign, op=sign.value, operand=self.power_operand())
        return self.postfix(self.primary())

    def postfix(self, node: N) -> N:
        while True:
            tok = self.tok
            if tok.kind != "op":
                return node
            if tok.value == "(":  # [f (1)]: the lexer has put a separator before the (
                self.next()
                args = self.arguments(")")
                node = N("index", tok, base=node, args=args)
            elif tok.value == "{":
                self.next()
                args = self.arguments("}")
                node = N("cellindex", tok, base=node, args=args)
            elif tok.value == "." and not tok.space:
                self.next()
                if self.tok.kind == "name" or self.tok.kind == "kw":
                    name = self.next().value
                    node = N("field", tok, base=node, name=name)
                elif self.is_op("("):
                    self.next()
                    key = self.expr()
                    self.expect_op(")")
                    node = N("dynfield", tok, base=node, key=key)
                else:
                    raise self.fail("Nom de champ attendu après « . ».")
            elif tok.value in ("'", ".'"):
                self.next()
                node = N("transpose", tok, op=tok.value, operand=node)
            else:
                return node

    def arguments(self, closer: str) -> list[N]:
        args: list[N] = []
        while not self.is_op(closer):
            if self.is_op(":") and self.peek().kind == "op" and self.peek().value in (",", closer):
                args.append(N("colon", self.next()))
            else:
                args.append(self.expr())
            if self.is_op(","):
                self.next()
            elif not self.is_op(closer):
                raise self.fail(f"« , » ou « {closer} » attendu.")
        self.next()
        return args

    def primary(self) -> N:
        tok = self.tok
        if tok.kind == "num":
            self.next()
            return N("num", tok, value=tok.number, text=tok.value)
        if tok.kind == "str":
            self.next()
            return N("str", tok, value=tok.value)
        if tok.kind == "name":
            self.next()
            return N("name", tok, id=tok.value)
        if tok.kind == "endidx":
            self.next()
            return N("end", tok)
        if tok.kind == "op":
            if tok.value == "(":
                self.next()
                inner = self.expr()
                self.expect_op(")")
                return N("paren", tok, value=inner)
            if tok.value == "[":
                self.next()
                return N("matrix", tok, rows=self.rows("]"))
            if tok.value == "{":
                self.next()
                return N("cell", tok, rows=self.rows("}"))
            if tok.value == "@":
                self.next()
                if self.is_op("("):
                    self.next()
                    params: list[str] = []
                    while not self.is_op(")"):
                        if self.tok.kind != "name":
                            raise self.fail("Nom de paramètre attendu dans @( ).")
                        params.append(self.next().value)
                        if self.is_op(","):
                            self.next()
                    self.next()
                    body = self.expr()
                    return N("lambda", tok, params=params, body=body)
                if self.tok.kind == "name":
                    name = self.next().value
                    if self.is_op("."):
                        raise self.fail("Poignée vers une méthode ou un paquet (@a.b) : non prise en charge.", code="UNSUPPORTED_CONSTRUCT")
                    return N("handle", tok, name=name)
                raise self.fail("Poignée de fonction mal formée après @.")
            if tok.value == ":":
                raise self.fail("« : » seul n'est permis que comme indice.")
        if tok.kind in ("nl", "eof"):
            raise self.fail("Expression incomplète en fin de ligne.")
        raise self.fail(f"« {tok.value} » inattendu.")

    def rows(self, closer: str) -> list[list[N]]:
        rows: list[list[N]] = []
        row: list[N] = []
        while True:
            if self.is_op(closer):
                self.next()
                if row:
                    rows.append(row)
                return rows
            if self.is_op(";"):
                self.next()
                if row:
                    rows.append(row)
                row = []
                continue
            if self.is_op(","):
                self.next()
                continue
            if self.tok.kind == "eof":
                raise self.fail(f"« {closer} » attendu.")
            row.append(self.expr())


def parse(tokens: list[Token]) -> File:
    return Parser(tokens).file()
