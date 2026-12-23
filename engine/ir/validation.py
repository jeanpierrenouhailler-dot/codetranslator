"""Validation rules for the current CodeTranslator IR version."""

from __future__ import annotations

from typing import Any

from engine.diagnostics.errors import IRValidationError
from engine.diagnostics.models import DiagnosticBag

from .schema import CURRENT_IR_VERSION, IRModule, IRStatement

VALID_TYPE_KINDS = {"primitive", "named", "generic", "union", "optional", "callable", "unknown"}
VALID_EXPR_KINDS = {"literal", "identifier", "call", "binary", "unary", "member", "array", "index", "conditional", "raw"}
VALID_STMT_KINDS = {
    "expression",
    "assignment",
    "return",
    "condition",
    "loop",
    "exception",
    "declaration",
    "break",
    "continue",
    "comment",
    "raw",
}
VALID_LOOP_KINDS = {"for", "foreach", "while", "do_while"}
VALID_VISIBILITIES = {"public", "protected", "private"}
VALID_IMPORT_KINDS = {"symbols", "namespace", "default", "side_effect"}


def _collect_statement_ids(stmt: IRStatement, seen: set[str], bag: DiagnosticBag) -> None:
    if not stmt.id or stmt.id in seen:
        bag.add_error("IR_DUPLICATE_ID", f"Duplicate or empty statement id: '{stmt.id}'", source="ir")
    seen.add(stmt.id)
    if stmt.kind not in VALID_STMT_KINDS:
        bag.add_error("IR_INVALID_STMT_KIND", f"Invalid statement kind: '{stmt.kind}'", source="ir")
    if stmt.location:
        for err in stmt.location.validate():
            bag.add_error("IR_INVALID_LOCATION", err, source="ir")
    if stmt.expression and stmt.expression.kind not in VALID_EXPR_KINDS:
        bag.add_error(
            "IR_INVALID_EXPR_KIND",
            f"Invalid expression kind: '{stmt.expression.kind}'",
            source="ir",
        )
    if stmt.condition_stmt:
        for sub in stmt.condition_stmt.consequent + stmt.condition_stmt.alternate:
            _collect_statement_ids(sub, seen, bag)
    if stmt.loop_stmt:
        if stmt.loop_stmt.loop_kind not in VALID_LOOP_KINDS:
            bag.add_error(
                "IR_INVALID_LOOP_KIND",
                f"Invalid loop kind: '{stmt.loop_stmt.loop_kind}'",
                source="ir",
            )
        for sub in stmt.loop_stmt.body:
            _collect_statement_ids(sub, seen, bag)
    if stmt.exception_stmt:
        if stmt.exception_stmt.action not in {"try_catch", "raise"}:
            bag.add_error(
                "IR_INVALID_EXCEPTION_ACTION",
                f"Invalid exception action: '{stmt.exception_stmt.action}'",
                source="ir",
            )
        for sub in (
            stmt.exception_stmt.try_body
            + stmt.exception_stmt.catch_body
            + stmt.exception_stmt.finally_body
        ):
            _collect_statement_ids(sub, seen, bag)


def validate_module(module: IRModule) -> DiagnosticBag:
    """Validate structural integrity, unique IDs, cross-references, and schema version."""
    bag = DiagnosticBag()
    seen_ids: set[str] = set()

    if module.schema_version != CURRENT_IR_VERSION:
        bag.add_error(
            "IR_UNSUPPORTED_VERSION",
            f"Expected IR schema version '{CURRENT_IR_VERSION}', got '{module.schema_version}'",
            source="ir",
            hint="Run migrate_ir_dict() before validation if upgrading from an older version.",
        )

    if not module.id.strip():
        bag.add_error("IR_EMPTY_ID", "Module id must not be empty", source="ir")
    else:
        seen_ids.add(module.id)

    if not module.name.strip():
        bag.add_error("IR_EMPTY_NAME", "Module name must not be empty", source="ir")

    if not module.path.strip() or "\x00" in module.path:
        bag.add_error("IR_INVALID_PATH", "Module path must be non-empty and contain no null bytes", source="ir")

    if not (0.0 <= module.provenance.confidence <= 1.0):
        bag.add_error(
            "IR_INVALID_CONFIDENCE",
            f"Provenance confidence must be between 0.0 and 1.0, got {module.provenance.confidence}",
            source="ir",
        )

    if module.provenance.ai_assisted and not module.provenance.ai_provider_id:
        bag.add_warning(
            "IR_MISSING_AI_PROVIDER",
            "AI-assisted IR element should record ai_provider_id for traceability",
            source="ir",
        )

    dep_ids: set[str] = set()
    for dep in module.dependencies:
        if not dep.id or dep.id in seen_ids:
            bag.add_error("IR_DUPLICATE_ID", f"Duplicate or empty dependency id: '{dep.id}'", source="ir")
        seen_ids.add(dep.id)
        dep_ids.add(dep.id)

    for imp in module.imports:
        if not imp.id or imp.id in seen_ids:
            bag.add_error("IR_DUPLICATE_ID", f"Duplicate or empty import id: '{imp.id}'", source="ir")
        seen_ids.add(imp.id)
        if imp.import_kind not in VALID_IMPORT_KINDS:
            bag.add_error("IR_INVALID_IMPORT_KIND", f"Invalid import kind: '{imp.import_kind}'", source="ir")
        if imp.dependency_ref and imp.dependency_ref not in dep_ids:
            bag.add_error(
                "IR_BROKEN_REF",
                f"Import '{imp.id}' references missing dependency '{imp.dependency_ref}'",
                source="ir",
            )

    for ir_type in module.types:
        if not ir_type.id or ir_type.id in seen_ids:
            bag.add_error("IR_DUPLICATE_ID", f"Duplicate or empty type id: '{ir_type.id}'", source="ir")
        seen_ids.add(ir_type.id)
        if ir_type.kind not in VALID_TYPE_KINDS:
            bag.add_error("IR_INVALID_TYPE_KIND", f"Invalid type kind: '{ir_type.kind}'", source="ir")

    for const in module.constants:
        if not const.id or const.id in seen_ids:
            bag.add_error("IR_DUPLICATE_ID", f"Duplicate or empty constant id: '{const.id}'", source="ir")
        seen_ids.add(const.id)

    for var in module.variables:
        if not var.id or var.id in seen_ids:
            bag.add_error("IR_DUPLICATE_ID", f"Duplicate or empty variable id: '{var.id}'", source="ir")
        seen_ids.add(var.id)

    for func in module.functions:
        if not func.id or func.id in seen_ids:
            bag.add_error("IR_DUPLICATE_ID", f"Duplicate or empty function id: '{func.id}'", source="ir")
        seen_ids.add(func.id)
        for param in func.parameters:
            if not param.id or param.id in seen_ids:
                bag.add_error("IR_DUPLICATE_ID", f"Duplicate or empty parameter id: '{param.id}'", source="ir")
            seen_ids.add(param.id)
        for stmt in func.body:
            _collect_statement_ids(stmt, seen_ids, bag)

    for cls in module.classes:
        if not cls.id or cls.id in seen_ids:
            bag.add_error("IR_DUPLICATE_ID", f"Duplicate or empty class id: '{cls.id}'", source="ir")
        seen_ids.add(cls.id)
        for field_var in cls.fields:
            if not field_var.id or field_var.id in seen_ids:
                bag.add_error("IR_DUPLICATE_ID", f"Duplicate or empty field id: '{field_var.id}'", source="ir")
            seen_ids.add(field_var.id)
        for method in cls.methods:
            if not method.id or method.id in seen_ids:
                bag.add_error("IR_DUPLICATE_ID", f"Duplicate or empty method id: '{method.id}'", source="ir")
            seen_ids.add(method.id)
            if method.visibility not in VALID_VISIBILITIES:
                bag.add_error(
                    "IR_INVALID_VISIBILITY",
                    f"Invalid method visibility: '{method.visibility}'",
                    source="ir",
                )
            for stmt in method.body:
                _collect_statement_ids(stmt, seen_ids, bag)

    for stmt in module.statements + module.entry_statements:
        _collect_statement_ids(stmt, seen_ids, bag)

    if module.location:
        for err in module.location.validate():
            bag.add_error("IR_INVALID_LOCATION", err, source="ir")

    return bag


def validate_module_dict(payload: dict[str, Any]) -> DiagnosticBag:
    """Validate a raw dictionary representing an IR module."""
    required_keys = ("schema_version", "id", "name", "path", "provenance")
    bag = DiagnosticBag()
    missing = [key for key in required_keys if key not in payload]
    if missing:
        for key in missing:
            bag.add_error("IR_MISSING_FIELD", f"Missing required field '{key}'", source="ir")
        return bag

    try:
        module = IRModule.from_dict(payload)
    except (KeyError, TypeError, ValueError) as exc:
        raise IRValidationError(f"Invalid IR structure: {exc}", issues=[str(exc)]) from exc

    return validate_module(module)
