"""Python AST -> IR parser with exact spans and strict subset diagnostics.

Uses Tree-sitter when `tree_sitter` + `tree_sitter_python` are available in Python,
and otherwise falls back transparently to Python's stdlib `ast` module (never executing
user code).
"""

from __future__ import annotations

import ast
import io
import tokenize

from engine.analysis import AnalysisResult
from engine.analysis.treesitter import create_python_parser
from engine.diagnostics.models import (
    Diagnostic,
    DiagnosticSeverity,
    SourceLocation,
    SourcePosition,
)
from engine.ir.schema import (
    CURRENT_IR_VERSION,
    IRConstant,
    IRCondition,
    IRDependency,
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

PROVEN_STDLIB_IMPORTS = {"math"}

_BIN_OPS: dict[type[ast.operator], str] = {
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.Div: "/",
    ast.FloorDiv: "//",
    ast.Mod: "%",
    ast.Pow: "**",
}

_CMP_OPS: dict[type[ast.cmpop], str] = {
    ast.Eq: "==",
    ast.NotEq: "!=",
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
}

_UNARY_OPS: dict[type[ast.unaryop], str] = {
    ast.UAdd: "+",
    ast.USub: "-",
    ast.Not: "not",
}

_PY_TYPE_MAP = {
    "int": ("int", "primitive"),
    "float": ("float", "primitive"),
    "str": ("string", "primitive"),
    "bool": ("bool", "primitive"),
    "None": ("null", "primitive"),
    "NoneType": ("null", "primitive"),
    "Any": ("any", "unknown"),
}


class _IDCounter:
    def __init__(self, prefix: str, file_path: str) -> None:
        self._prefix = prefix
        self._file_path = file_path
        self._count = 0

    def next(self, kind: str) -> str:
        self._count += 1
        return generate_stable_id(kind, f"{self._prefix}:{self._count}", self._file_path)


def _loc(file_path: str, node: ast.AST) -> SourceLocation | None:
    lineno = getattr(node, "lineno", None)
    col = getattr(node, "col_offset", None)
    if lineno is None or col is None:
        return None
    end_lineno = getattr(node, "end_lineno", lineno) or lineno
    end_col = getattr(node, "end_col_offset", col + 1) or (col + 1)
    start_pos = SourcePosition(line=max(1, int(lineno)), column=max(1, int(col) + 1))
    end_pos = SourcePosition(line=max(start_pos.line, int(end_lineno)), column=max(1, int(end_col) + 1))
    if (end_pos.line, end_pos.column) < (start_pos.line, start_pos.column):
        end_pos = start_pos
    return SourceLocation(file_path=file_path, start=start_pos, end=end_pos, language_id="python")


def _extract_comments(source: str) -> tuple[str, ...]:
    comments: list[str] = []
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        for tok in tokens:
            if tok.type == tokenize.COMMENT:
                comments.append(tok.string.lstrip("#").strip())
    except tokenize.TokenError:
        pass
    return tuple(comments)


class _PythonIRBuilder:
    def __init__(self, file_path: str, source: str) -> None:
        self.file_path = file_path
        self.source = source
        self.ids = _IDCounter("py", file_path)
        self.diagnostics: list[Diagnostic] = []
        self.blocked = False

    def diag(
        self,
        code: str,
        message: str,
        severity: DiagnosticSeverity,
        node: ast.AST | None = None,
        hint: str | None = None,
        blocking: bool = False,
    ) -> None:
        if blocking:
            self.blocked = True
        self.diagnostics.append(
            Diagnostic(
                code=code,
                message=message,
                severity=severity,
                source="python",
                location=_loc(self.file_path, node) if node is not None else None,
                hint=hint,
            )
        )

    def convert_type(self, node: ast.expr | None) -> IRType | None:
        if node is None:
            return None
        if isinstance(node, ast.Name):
            if node.id in _PY_TYPE_MAP:
                canonical, kind = _PY_TYPE_MAP[node.id]
                return IRType(id=self.ids.next("type"), name=canonical, kind=kind, location=_loc(self.file_path, node))
            self.diag(
                "TYPE_MAPPING_UNCERTAIN",
                f"Type Python '{node.id}' sans équivalence primitive garantie.",
                DiagnosticSeverity.WARNING,
                node,
                hint="Utilisez int, float, str, bool, None ou list[T].",
            )
            return IRType(id=self.ids.next("type"), name=node.id, kind="named", location=_loc(self.file_path, node))
        if isinstance(node, ast.Constant) and node.value is None:
            return IRType(id=self.ids.next("type"), name="null", kind="primitive", location=_loc(self.file_path, node))
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            if node.value.id in ("list", "List"):
                inner = self.convert_type(node.slice)
                return IRType(
                    id=self.ids.next("type"),
                    name="array",
                    kind="generic",
                    type_args=(inner,) if inner else (),
                    location=_loc(self.file_path, node),
                )
            self.diag(
                "TYPE_MAPPING_UNCERTAIN",
                f"Type générique Python '{node.value.id}[...]' hors du sous-ensemble Phase 1.",
                DiagnosticSeverity.WARNING,
                node,
            )
            return IRType(id=self.ids.next("type"), name=ast.unparse(node), kind="unknown", location=_loc(self.file_path, node))
        self.diag(
            "TYPE_MAPPING_UNCERTAIN",
            f"Annotation de type non reconnue : '{ast.unparse(node)}'.",
            DiagnosticSeverity.WARNING,
            node,
        )
        return IRType(id=self.ids.next("type"), name=ast.unparse(node), kind="unknown", location=_loc(self.file_path, node))

    def convert_expr(self, node: ast.expr) -> IRExpression:
        loc = _loc(self.file_path, node)
        if isinstance(node, ast.Constant):
            val = node.value
            if isinstance(val, bool):
                ltype = "bool"
                raw = "true" if val else "false"
            elif isinstance(val, int):
                ltype = "int"
                raw = str(val)
            elif isinstance(val, float):
                ltype = "float"
                raw = repr(val)
            elif isinstance(val, str):
                ltype = "string"
                raw = val
            elif val is None:
                ltype = "null"
                raw = "null"
            else:
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    f"Littéral Python non pris en charge : {type(val).__name__}.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
                return IRExpression(id=self.ids.next("expr"), kind="raw", raw=repr(val), location=loc)
            return IRExpression(id=self.ids.next("expr"), kind="literal", raw=raw, literal_type=ltype, location=loc)

        if isinstance(node, ast.Name):
            return IRExpression(id=self.ids.next("expr"), kind="identifier", raw=node.id, location=loc)

        if isinstance(node, ast.List):
            return IRExpression(
                id=self.ids.next("expr"),
                kind="array",
                operands=tuple(self.convert_expr(e) for e in node.elts),
                location=loc,
            )

        if isinstance(node, ast.Attribute):
            return IRExpression(
                id=self.ids.next("expr"),
                kind="member",
                raw=node.attr,
                operands=(self.convert_expr(node.value),),
                location=loc,
            )

        if isinstance(node, ast.Subscript):
            if isinstance(node.slice, ast.Slice):
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    "Le slicing Python (arr[a:b]) n'est pas pris en charge en Phase 1.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
                return IRExpression(id=self.ids.next("expr"), kind="raw", raw=ast.unparse(node), location=loc)
            return IRExpression(
                id=self.ids.next("expr"),
                kind="index",
                operands=(self.convert_expr(node.value), self.convert_expr(node.slice)),
                location=loc,
            )

        if isinstance(node, ast.UnaryOp):
            op = _UNARY_OPS.get(type(node.op))
            if op is None:
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    f"Opérateur unaire non pris en charge : {type(node.op).__name__}.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
                return IRExpression(id=self.ids.next("expr"), kind="raw", raw=ast.unparse(node), location=loc)
            return IRExpression(
                id=self.ids.next("expr"),
                kind="unary",
                operator=op,
                operands=(self.convert_expr(node.operand),),
                location=loc,
            )

        if isinstance(node, ast.BinOp):
            op = _BIN_OPS.get(type(node.op))
            if op is None:
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    f"Opérateur binaire non pris en charge : {type(node.op).__name__}.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
                return IRExpression(id=self.ids.next("expr"), kind="raw", raw=ast.unparse(node), location=loc)
            if op == "//":
                self.diag(
                    "SEMANTIC_DIFFERENCE",
                    "Division entière Python '//' : arrondie vers le bas, ce que le code cible reproduit "
                    "(Math.floor en TypeScript et JavaScript, Math.floorDiv en Java, pyrt::floordiv en C++ et en Rust).",
                    DiagnosticSeverity.INFO,
                    node,
                )
            return IRExpression(
                id=self.ids.next("expr"),
                kind="binary",
                operator=op,
                operands=(self.convert_expr(node.left), self.convert_expr(node.right)),
                location=loc,
            )

        if isinstance(node, ast.BoolOp):
            op = "and" if isinstance(node.op, ast.And) else "or"
            expr = self.convert_expr(node.values[0])
            for value in node.values[1:]:
                expr = IRExpression(
                    id=self.ids.next("expr"),
                    kind="binary",
                    operator=op,
                    operands=(expr, self.convert_expr(value)),
                    location=loc,
                )
            return expr

        if isinstance(node, ast.Compare):
            if len(node.ops) != 1 or len(node.comparators) != 1:
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    "Les comparaisons chaînées (ex. a < b < c) ne sont pas prises en charge en Phase 1.",
                    DiagnosticSeverity.ERROR,
                    node,
                    hint="Réécrivez avec 'and' : a < b and b < c.",
                    blocking=True,
                )
                return IRExpression(id=self.ids.next("expr"), kind="raw", raw=ast.unparse(node), location=loc)
            op = _CMP_OPS.get(type(node.ops[0]))
            if op is None:
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    f"Opérateur de comparaison non pris en charge : {type(node.ops[0]).__name__}.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
                return IRExpression(id=self.ids.next("expr"), kind="raw", raw=ast.unparse(node), location=loc)
            return IRExpression(
                id=self.ids.next("expr"),
                kind="binary",
                operator=op,
                operands=(self.convert_expr(node.left), self.convert_expr(node.comparators[0])),
                location=loc,
            )

        if isinstance(node, ast.Call):
            if node.keywords:
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    "Les arguments nommés (keyword arguments) ne sont pas pris en charge en Phase 1.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
            if isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec", "__import__"):
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    f"Appel dynamique interdit/non pris en charge : '{node.func.id}'.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
            callee_expr = self.convert_expr(node.func)
            callee_name = ast.unparse(node.func)
            return IRExpression(
                id=self.ids.next("expr"),
                kind="call",
                callee=callee_name,
                operands=(callee_expr, *(self.convert_expr(a) for a in node.args)),
                location=loc,
            )

        if isinstance(node, (ast.Lambda, ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp, ast.Await, ast.Yield, ast.YieldFrom)):
            self.diag(
                "UNSUPPORTED_CONSTRUCT",
                f"Construction Python hors sous-ensemble Phase 1 : {type(node).__name__}.",
                DiagnosticSeverity.ERROR,
                node,
                blocking=True,
            )
            return IRExpression(id=self.ids.next("expr"), kind="raw", raw=ast.unparse(node), location=loc)

        self.diag(
            "UNSUPPORTED_CONSTRUCT",
            f"Expression Python non prise en charge : {type(node).__name__}.",
            DiagnosticSeverity.ERROR,
            node,
            blocking=True,
        )
        return IRExpression(id=self.ids.next("expr"), kind="raw", raw=ast.unparse(node), location=loc)

    def convert_stmt(self, node: ast.stmt) -> IRStatement | None:
        loc = _loc(self.file_path, node)

        if isinstance(node, ast.Return):
            val = self.convert_expr(node.value) if node.value is not None else None
            return IRStatement(
                id=self.ids.next("stmt"),
                kind="return",
                return_stmt=IRReturn(id=self.ids.next("ret"), value=val, location=loc),
                location=loc,
            )

        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            t_ref = self.convert_type(node.annotation)
            init = self.convert_expr(node.value) if node.value is not None else None
            is_const = node.target.id.isupper()
            return IRStatement(
                id=self.ids.next("stmt"),
                kind="declaration",
                variable_decl=IRVariable(
                    id=self.ids.next("var"),
                    name=node.target.id,
                    type_ref=t_ref,
                    initializer=init,
                    mutable=not is_const,
                    scope="local",
                    location=loc,
                ),
                location=loc,
            )

        if isinstance(node, ast.Assign):
            if len(node.targets) != 1:
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    "Les affectations multiples (a = b = 1) ne sont pas prises en charge en Phase 1.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
                return None
            target = node.targets[0]
            if isinstance(target, ast.Name):
                return IRStatement(
                    id=self.ids.next("stmt"),
                    kind="assignment",
                    target=IRExpression(id=self.ids.next("expr"), kind="identifier", raw=target.id, location=_loc(self.file_path, target)),
                    operator="=",
                    expression=self.convert_expr(node.value),
                    location=loc,
                )
            if isinstance(target, ast.Subscript):
                return IRStatement(
                    id=self.ids.next("stmt"),
                    kind="assignment",
                    target=self.convert_expr(target),
                    operator="=",
                    expression=self.convert_expr(node.value),
                    location=loc,
                )
            self.diag(
                "UNSUPPORTED_CONSTRUCT",
                f"Cible d'affectation non prise en charge : {type(target).__name__}.",
                DiagnosticSeverity.ERROR,
                node,
                blocking=True,
            )
            return None

        if isinstance(node, ast.AugAssign):
            op = _BIN_OPS.get(type(node.op))
            if op is None or op == "//":
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    f"Opérateur d'affectation composée non pris en charge : {type(node.op).__name__}.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
                return None
            return IRStatement(
                id=self.ids.next("stmt"),
                kind="assignment",
                target=self.convert_expr(node.target),
                operator=f"{op}=",
                expression=self.convert_expr(node.value),
                location=loc,
            )

        if isinstance(node, ast.If):
            test = self.convert_expr(node.test)
            consequent = tuple(s for s in (self.convert_stmt(x) for x in node.body) if s is not None)
            alternate = tuple(s for s in (self.convert_stmt(x) for x in node.orelse) if s is not None)
            return IRStatement(
                id=self.ids.next("stmt"),
                kind="condition",
                condition_stmt=IRCondition(
                    id=self.ids.next("cond"),
                    test=test,
                    consequent=consequent,
                    alternate=alternate,
                    location=loc,
                ),
                location=loc,
            )

        if isinstance(node, ast.While):
            if node.orelse:
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    "La clause 'else' sur une boucle while n'est pas prise en charge.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
            body = tuple(s for s in (self.convert_stmt(x) for x in node.body) if s is not None)
            return IRStatement(
                id=self.ids.next("stmt"),
                kind="loop",
                loop_stmt=IRLoop(
                    id=self.ids.next("loop"),
                    loop_kind="while",
                    condition=self.convert_expr(node.test),
                    body=body,
                    location=loc,
                ),
                location=loc,
            )

        if isinstance(node, ast.For):
            if node.orelse or not isinstance(node.target, ast.Name):
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    "Seules les boucles 'for x in ...' simples sans clause else sont prises en charge.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
                return None
            binding = node.target.id
            body = tuple(s for s in (self.convert_stmt(x) for x in node.body) if s is not None)
            if (
                isinstance(node.iter, ast.Call)
                and isinstance(node.iter.func, ast.Name)
                and node.iter.func.id == "range"
                and 1 <= len(node.iter.args) <= 3
            ):
                args = node.iter.args
                if len(args) == 1:
                    start_expr = IRExpression(id=self.ids.next("expr"), kind="literal", raw="0", literal_type="int")
                    stop_expr = self.convert_expr(args[0])
                    step_expr = IRExpression(id=self.ids.next("expr"), kind="literal", raw="1", literal_type="int")
                elif len(args) == 2:
                    start_expr = self.convert_expr(args[0])
                    stop_expr = self.convert_expr(args[1])
                    step_expr = IRExpression(id=self.ids.next("expr"), kind="literal", raw="1", literal_type="int")
                else:
                    start_expr = self.convert_expr(args[0])
                    stop_expr = self.convert_expr(args[1])
                    step_expr = self.convert_expr(args[2])

                init_stmt = IRStatement(
                    id=self.ids.next("stmt"),
                    kind="declaration",
                    variable_decl=IRVariable(
                        id=self.ids.next("var"),
                        name=binding,
                        type_ref=IRType(id=self.ids.next("type"), name="int", kind="primitive"),
                        initializer=start_expr,
                        mutable=True,
                        scope="local",
                    ),
                )
                step_sign = _literal_int_sign(args[2]) if len(args) == 3 else 1
                if step_sign is None:
                    self.diag(
                        "UNSUPPORTED_CONSTRUCT",
                        "range() avec un pas non littéral ou nul : le sens de la boucle ne peut pas être établi.",
                        DiagnosticSeverity.ERROR,
                        node,
                        blocking=True,
                    )
                    return None
                cond_expr = IRExpression(
                    id=self.ids.next("expr"),
                    kind="binary",
                    operator="<" if step_sign > 0 else ">",
                    operands=(
                        IRExpression(id=self.ids.next("expr"), kind="identifier", raw=binding),
                        stop_expr,
                    ),
                )
                update_stmt = IRStatement(
                    id=self.ids.next("stmt"),
                    kind="assignment",
                    target=IRExpression(id=self.ids.next("expr"), kind="identifier", raw=binding),
                    operator="+=",
                    expression=step_expr,
                )
                return IRStatement(
                    id=self.ids.next("stmt"),
                    kind="loop",
                    loop_stmt=IRLoop(
                        id=self.ids.next("loop"),
                        loop_kind="for",
                        binding_name=binding,
                        init_stmt=init_stmt,
                        condition=cond_expr,
                        update_stmt=update_stmt,
                        body=body,
                        location=loc,
                    ),
                    location=loc,
                )

            return IRStatement(
                id=self.ids.next("stmt"),
                kind="loop",
                loop_stmt=IRLoop(
                    id=self.ids.next("loop"),
                    loop_kind="foreach",
                    binding_name=binding,
                    iterable=self.convert_expr(node.iter),
                    body=body,
                    location=loc,
                ),
                location=loc,
            )

        if isinstance(node, ast.Try):
            try_body = tuple(s for s in (self.convert_stmt(x) for x in node.body) if s is not None)
            finally_body = tuple(s for s in (self.convert_stmt(x) for x in node.finalbody) if s is not None)
            catch_body: tuple[IRStatement, ...] = ()
            binding_name: str | None = None
            err_type: IRType | None = None
            if len(node.handlers) > 1:
                self.diag(
                    "SEMANTIC_DIFFERENCE",
                    "Plusieurs blocs 'except' ne peuvent pas être fusionnés sans changer le comportement.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
            if node.handlers:
                handler = node.handlers[0]
                binding_name = handler.name or "err"
                if isinstance(handler.type, ast.Name):
                    err_type = IRType(id=self.ids.next("type"), name=handler.type.id, kind="named")
                catch_body = tuple(s for s in (self.convert_stmt(x) for x in handler.body) if s is not None)
            if node.orelse:
                self.diag(
                    "UNSUPPORTED_CONSTRUCT",
                    "La clause 'else' sur un bloc try/except n'est pas prise en charge.",
                    DiagnosticSeverity.ERROR,
                    node,
                    blocking=True,
                )
            return IRStatement(
                id=self.ids.next("stmt"),
                kind="exception",
                exception_stmt=IRException(
                    id=self.ids.next("exc"),
                    action="try_catch",
                    error_type=err_type,
                    binding_name=binding_name,
                    try_body=try_body,
                    catch_body=catch_body,
                    finally_body=finally_body,
                    location=loc,
                ),
                location=loc,
            )

        if isinstance(node, ast.Raise):
            msg_expr: IRExpression | None = None
            err_type = None
            if isinstance(node.exc, ast.Call) and isinstance(node.exc.func, ast.Name):
                err_type = IRType(id=self.ids.next("type"), name=node.exc.func.id, kind="named")
                if node.exc.args:
                    msg_expr = self.convert_expr(node.exc.args[0])
            elif node.exc is not None:
                msg_expr = self.convert_expr(node.exc)
            return IRStatement(
                id=self.ids.next("stmt"),
                kind="exception",
                exception_stmt=IRException(
                    id=self.ids.next("exc"),
                    action="raise",
                    error_type=err_type,
                    message_expr=msg_expr,
                    location=loc,
                ),
                location=loc,
            )

        if isinstance(node, ast.Break):
            return IRStatement(id=self.ids.next("stmt"), kind="break", location=loc)

        if isinstance(node, ast.Continue):
            return IRStatement(id=self.ids.next("stmt"), kind="continue", location=loc)

        if isinstance(node, ast.Pass):
            return IRStatement(id=self.ids.next("stmt"), kind="comment", text="pass", location=loc)

        if isinstance(node, ast.Expr):
            # Preserve standalone docstrings inside function bodies cleanly
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                return IRStatement(id=self.ids.next("stmt"), kind="comment", text=node.value.value, location=loc)
            return IRStatement(
                id=self.ids.next("stmt"),
                kind="expression",
                expression=self.convert_expr(node.value),
                location=loc,
            )

        if isinstance(node, ast.Assert):
            message = self.convert_expr(node.msg) if node.msg is not None else IRExpression(
                id=self.ids.next("expr"), kind="literal", raw="assertion échouée", literal_type="string", location=loc
            )
            raise_stmt = IRStatement(
                id=self.ids.next("stmt"),
                kind="exception",
                exception_stmt=IRException(
                    id=self.ids.next("exc"),
                    action="raise",
                    error_type=IRType(id=self.ids.next("type"), name="AssertionError", kind="named"),
                    message_expr=message,
                    location=loc,
                ),
                location=loc,
            )
            return IRStatement(
                id=self.ids.next("stmt"),
                kind="condition",
                condition_stmt=IRCondition(
                    id=self.ids.next("cond"),
                    test=IRExpression(
                        id=self.ids.next("expr"),
                        kind="unary",
                        operator="not",
                        operands=(self.convert_expr(node.test),),
                        location=loc,
                    ),
                    consequent=(raise_stmt,),
                    location=loc,
                ),
                location=loc,
            )

        if isinstance(node, (ast.ClassDef, ast.AsyncFunctionDef, ast.With, ast.AsyncWith, ast.Match, ast.FunctionDef)):
            self.diag(
                "UNSUPPORTED_CONSTRUCT",
                f"Instruction Python hors sous-ensemble Phase 1 : {type(node).__name__}.",
                DiagnosticSeverity.ERROR,
                node,
                blocking=True,
            )
            return None

        self.diag(
            "UNSUPPORTED_CONSTRUCT",
            f"Instruction Python non prise en charge : {type(node).__name__}.",
            DiagnosticSeverity.ERROR,
            node,
            blocking=True,
        )
        return None

    def convert_function(self, node: ast.FunctionDef) -> IRFunction:
        loc = _loc(self.file_path, node)
        if node.decorator_list:
            self.diag(
                "UNSUPPORTED_CONSTRUCT",
                f"Les décorateurs sur '{node.name}' ne sont pas pris en charge en Phase 1.",
                DiagnosticSeverity.ERROR,
                node,
                blocking=True,
            )
        if node.args.vararg or node.args.kwarg or node.args.kwonlyargs or node.args.posonlyargs:
            self.diag(
                "UNSUPPORTED_CONSTRUCT",
                f"Les paramètres *args / **kwargs / keyword-only sur '{node.name}' ne sont pas pris en charge en Phase 1.",
                DiagnosticSeverity.ERROR,
                node,
                blocking=True,
            )

        params: list[IRParameter] = []
        num_args = len(node.args.args)
        defaults = node.args.defaults
        default_offset = num_args - len(defaults)
        for idx, arg in enumerate(node.args.args):
            default_expr = None
            if idx >= default_offset:
                default_expr = self.convert_expr(defaults[idx - default_offset])
            params.append(
                IRParameter(
                    id=self.ids.next("param"),
                    name=arg.arg,
                    type_ref=self.convert_type(arg.annotation),
                    default_value=default_expr,
                    location=_loc(self.file_path, arg),
                )
            )

        docstring = ast.get_docstring(node)
        raw_body = list(node.body)
        if docstring is not None and raw_body and isinstance(raw_body[0], ast.Expr) and isinstance(raw_body[0].value, ast.Constant):
            raw_body = raw_body[1:]

        stmts = tuple(s for s in (self.convert_stmt(x) for x in raw_body) if s is not None)
        return IRFunction(
            id=self.ids.next("fn"),
            name=node.name,
            parameters=tuple(params),
            return_type=self.convert_type(node.returns),
            body=stmts,
            exported=not node.name.startswith("_"),
            docstring=docstring,
            location=loc,
        )


def _literal_int_sign(node: ast.expr) -> int | None:
    """Sign of a literal integer step, or None when it is dynamic or zero."""
    sign = 1
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        node, sign = node.operand, -1
    if isinstance(node, ast.Constant) and type(node.value) is int and node.value != 0:
        return sign if node.value > 0 else -sign
    return None


def _is_main_guard(node: ast.stmt) -> bool:
    """Match exactly `if __name__ == "__main__":` without an else branch."""
    if not (isinstance(node, ast.If) and not node.orelse and isinstance(node.test, ast.Compare)):
        return False
    test = node.test
    if len(test.ops) != 1 or not isinstance(test.ops[0], ast.Eq):
        return False
    sides = [test.left, test.comparators[0]]
    return any(isinstance(s, ast.Name) and s.id == "__name__" for s in sides) and any(
        isinstance(s, ast.Constant) and s.value == "__main__" for s in sides
    )


def parse_python_to_ir(file_path: str, source: str) -> AnalysisResult:
    """Parse Python source into a versioned IRModule without executing code."""
    ts_parser = create_python_parser()
    parser_label = (
        "tree-sitter-python (available)" if ts_parser is not None else "python-stdlib-ast (tree-sitter non installé)"
    )

    try:
        tree = ast.parse(source, filename=file_path)
    except SyntaxError as exc:
        line = max(1, exc.lineno or 1)
        col = max(1, exc.offset or 1)
        return AnalysisResult(
            status="error",
            source_language="python",
            file_path=file_path,
            message=f"Erreur de syntaxe Python ligne {line}, colonne {col} : {exc.msg}",
            diagnostics=(
                Diagnostic(
                    code="PARSE_ERROR",
                    message=exc.msg or "Erreur de syntaxe Python",
                    severity=DiagnosticSeverity.ERROR,
                    source="python",
                    location=SourceLocation(
                        file_path=file_path,
                        start=SourcePosition(line=line, column=col),
                        end=SourcePosition(line=line, column=col + 1),
                        language_id="python",
                    ),
                ),
            ),
            metadata={"parser_backend": parser_label},
        )

    builder = _PythonIRBuilder(file_path, source)
    imports: list[IRImport] = []
    dependencies: list[IRDependency] = []
    constants: list[IRConstant] = []
    variables: list[IRVariable] = []
    functions: list[IRFunction] = []
    statements: list[IRStatement] = []
    entry_statements: list[IRStatement] = []

    module_name = file_path.rsplit("/", 1)[-1].removesuffix(".py") or "module"

    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                dep_id = builder.ids.next("dep")
                dependencies.append(
                    IRDependency(
                        id=dep_id,
                        name=alias.name,
                        scope="stdlib" if alias.name in PROVEN_STDLIB_IMPORTS else "runtime",
                        location=_loc(file_path, node),
                    )
                )
                imports.append(
                    IRImport(
                        id=builder.ids.next("imp"),
                        source=alias.name,
                        alias=alias.asname,
                        dependency_ref=dep_id,
                        import_kind="namespace",
                        location=_loc(file_path, node),
                    )
                )
                if alias.name not in PROVEN_STDLIB_IMPORTS:
                    builder.diag(
                        "IMPORT_NOT_RESOLVED",
                        f"L'import Python '{alias.name}' n'a pas d'équivalence TypeScript démontrée.",
                        DiagnosticSeverity.WARNING,
                        node,
                    )
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            dep_id = builder.ids.next("dep")
            dependencies.append(
                IRDependency(
                    id=dep_id,
                    name="." * node.level + mod,
                    scope="stdlib" if mod in PROVEN_STDLIB_IMPORTS else "runtime",
                    location=_loc(file_path, node),
                )
            )
            imports.append(
                IRImport(
                    id=builder.ids.next("imp"),
                    source=mod,
                    symbols=tuple(a.name for a in node.names),
                    is_relative=node.level > 0,
                    level=node.level,
                    bindings=tuple(IRImportBinding(name=a.name, local_name=a.asname or a.name) for a in node.names),
                    dependency_ref=dep_id,
                    location=_loc(file_path, node),
                )
            )
            if mod not in PROVEN_STDLIB_IMPORTS:
                builder.diag(
                    "IMPORT_NOT_RESOLVED",
                    f"L'import Python 'from {mod} import ...' n'a pas d'équivalence TypeScript démontrée.",
                    DiagnosticSeverity.WARNING,
                    node,
                )
        elif isinstance(node, ast.If) and _is_main_guard(node):
            for sub in node.body:
                converted = builder.convert_stmt(sub)
                if converted is not None:
                    entry_statements.append(converted)
        elif isinstance(node, ast.FunctionDef):
            functions.append(builder.convert_function(node))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            t_ref = builder.convert_type(node.annotation)
            val_expr = builder.convert_expr(node.value)
            if node.target.id.isupper():
                constants.append(
                    IRConstant(
                        id=builder.ids.next("const"),
                        name=node.target.id,
                        value=val_expr,
                        type_ref=t_ref,
                        exported=True,
                        location=_loc(file_path, node),
                    )
                )
            else:
                variables.append(
                    IRVariable(
                        id=builder.ids.next("var"),
                        name=node.target.id,
                        type_ref=t_ref,
                        initializer=val_expr,
                        mutable=True,
                        scope="module",
                        location=_loc(file_path, node),
                    )
                )
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target_name = node.targets[0].id
            val_expr = builder.convert_expr(node.value)
            if target_name.isupper():
                constants.append(
                    IRConstant(
                        id=builder.ids.next("const"),
                        name=target_name,
                        value=val_expr,
                        exported=True,
                        location=_loc(file_path, node),
                    )
                )
            else:
                variables.append(
                    IRVariable(
                        id=builder.ids.next("var"),
                        name=target_name,
                        initializer=val_expr,
                        mutable=True,
                        scope="module",
                        location=_loc(file_path, node),
                    )
                )
        elif isinstance(node, (ast.ClassDef, ast.AsyncFunctionDef)):
            builder.diag(
                "UNSUPPORTED_CONSTRUCT",
                f"Construction Python '{type(node).__name__}' non prise en charge en Phase 1.",
                DiagnosticSeverity.ERROR,
                node,
                blocking=True,
            )
        else:
            stmt = builder.convert_stmt(node)
            if stmt is not None:
                statements.append(stmt)

    module = IRModule(
        schema_version=CURRENT_IR_VERSION,
        id=generate_stable_id("module", module_name, file_path),
        name=module_name,
        path=file_path,
        provenance=ProvenanceMetadata(
            source_language="python",
            adapter_id="python",
            adapter_version="0.2.0-phase1",
            parser=parser_label,
            confidence=0.95 if not builder.blocked else 0.0,
        ),
        imports=tuple(imports),
        dependencies=tuple(dependencies),
        constants=tuple(constants),
        variables=tuple(variables),
        functions=tuple(functions),
        statements=tuple(statements),
        entry_statements=tuple(entry_statements),
        comments=_extract_comments(source),
        diagnostics=tuple(builder.diagnostics),
    )

    status = "error" if builder.blocked else "completed"
    msg = (
        "Constructions non prises en charge détectées — traduction bloquée."
        if builder.blocked
        else f"Analyse Python vers IR v{CURRENT_IR_VERSION} réussie."
    )
    return AnalysisResult(
        status=status,
        source_language="python",
        file_path=file_path,
        message=msg,
        ir_module=module,
        diagnostics=tuple(builder.diagnostics),
        metadata={"parser_backend": parser_label, "blocked": builder.blocked},
    )
