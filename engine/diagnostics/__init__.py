"""Diagnostics and structured error handling for CodeTranslator."""

from .models import (
    Diagnostic,
    DiagnosticBag,
    DiagnosticSeverity,
    SourceLocation,
    SourcePosition,
)
from .errors import (
    AdapterNotFoundError,
    AdapterUnavailableError,
    AIProviderError,
    CodeTranslatorError,
    IRValidationError,
    PathSecurityError,
    SandboxPolicyError,
)

__all__ = [
    "Diagnostic",
    "DiagnosticBag",
    "DiagnosticSeverity",
    "SourceLocation",
    "SourcePosition",
    "CodeTranslatorError",
    "IRValidationError",
    "AdapterNotFoundError",
    "AdapterUnavailableError",
    "AIProviderError",
    "SandboxPolicyError",
    "PathSecurityError",
]
