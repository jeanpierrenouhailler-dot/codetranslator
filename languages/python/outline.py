"""Extract imports, symbols and entry points from Python source (stdlib ast only)."""

from __future__ import annotations

import ast

from engine.analysis.outline import ModuleOutline, OutlineSymbol, RawImport

from .parser import _is_main_guard

_DYNAMIC_CALLS = {"__import__", "import_module", "run_path", "run_module", "exec", "eval"}


def _signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return f"{node.name}({ast.unparse(node.args)}){returns}"


def outline_python(file_path: str, source: str) -> ModuleOutline:
    try:
        tree = ast.parse(source, filename=file_path)
    except (SyntaxError, ValueError, RecursionError) as exc:
        return ModuleOutline(path=file_path, parse_error=str(exc))

    imports: list[RawImport] = []
    members: dict[str, set[str]] = {}
    dynamic = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(RawImport(alias.name, "namespace", node.lineno, alias=alias.asname))
        elif isinstance(node, ast.ImportFrom):
            wildcard = any(a.name == "*" for a in node.names)
            imports.append(
                RawImport(
                    node.module or "",
                    "wildcard" if wildcard else "symbols",
                    node.lineno,
                    level=node.level,
                    names=tuple((a.name, a.asname or a.name) for a in node.names if a.name != "*"),
                )
            )
        elif isinstance(node, ast.Attribute):
            members.setdefault(ast.unparse(node.value), set()).add(node.attr)
        elif isinstance(node, ast.Call):
            called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            dynamic = dynamic or called in _DYNAMIC_CALLS

    symbols: list[OutlineSymbol] = []
    guard = top_level = False
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(OutlineSymbol(stmt.name, "function", stmt.lineno, signature=_signature(stmt)))
        elif isinstance(stmt, ast.ClassDef):
            symbols.append(OutlineSymbol(stmt.name, "class", stmt.lineno, signature=f"class {stmt.name}"))
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    kind = "constant" if target.id.isupper() else "variable"
                    symbols.append(OutlineSymbol(target.id, kind, stmt.lineno, signature=target.id))
        elif isinstance(stmt, (ast.Import, ast.ImportFrom, ast.Pass)):
            continue
        elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
            continue
        elif _is_main_guard(stmt):
            guard = True
        else:
            top_level = True
    imports.sort(key=lambda i: i.line)
    return ModuleOutline(
        path=file_path,
        imports=tuple(imports),
        symbols=tuple(symbols),
        has_main_guard=guard,
        has_top_level_code=top_level,
        has_dynamic_import=dynamic,
        used_members={k: tuple(sorted(v)) for k, v in members.items()},
    )
