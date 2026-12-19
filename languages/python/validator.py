"""Syntax validator for generated Python code (zero code execution)."""

from __future__ import annotations

import ast

from engine.diagnostics.models import (
    Diagnostic,
    DiagnosticSeverity,
    SourceLocation,
    SourcePosition,
)
from engine.validation import ValidationReport


def validate_python_syntax(file_path: str, content: str) -> ValidationReport:
    """Validate Python syntax using stdlib ast.parse without executing any code."""
    try:
        ast.parse(content, filename=file_path)
    except SyntaxError as exc:
        line = max(1, exc.lineno or 1)
        col = max(1, exc.offset or 1)
        return ValidationReport(
            status="failed",
            language_id="python",
            message=f"Erreur de syntaxe Python générée ligne {line}, colonne {col} : {exc.msg}",
            syntax_valid=False,
            functional_valid=None,
            diagnostics=(
                Diagnostic(
                    code="TARGET_VALIDATION_ERROR",
                    message=exc.msg or "SyntaxError",
                    severity=DiagnosticSeverity.ERROR,
                    source="python-validator",
                    location=SourceLocation(
                        file_path=file_path,
                        start=SourcePosition(line=line, column=col),
                        end=SourcePosition(line=line, column=col + 1),
                        language_id="python",
                    ),
                ),
            ),
            metadata={"validator": "python-stdlib-ast"},
        )
    return ValidationReport(
        status="passed",
        language_id="python",
        message="Syntaxe Python validée (ast.parse, aucune exécution).",
        syntax_valid=True,
        functional_valid=None,
        metadata={"validator": "python-stdlib-ast"},
    )
