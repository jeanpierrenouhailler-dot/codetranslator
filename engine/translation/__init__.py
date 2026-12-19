"""Translation orchestration contracts (explicitly decoupled from UI and AI)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from engine.diagnostics.models import Diagnostic


@dataclass(frozen=True)
class TranslationRequest:
    """Request to analyze or translate code between two languages."""

    source_language: str
    target_language: str
    file_path: str
    content: str
    use_ai: bool = False
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TranslationResult:
    """Structured translation output carrying IR, diagnostics, and target validation."""

    status: str  # completed | blocked | unavailable | not_implemented | error | experimental
    source_language: str
    target_language: str
    message: str
    translated_code: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    ai_used: bool = False
    warnings: tuple[str, ...] = ()
    blocked: bool = False
    parser_backend: str | None = None
    ir_module: dict[str, Any] | None = None
    validation: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "source_language": self.source_language,
            "target_language": self.target_language,
            "message": self.message,
            "translated_code": self.translated_code,
            "diagnostics": [d.to_dict() for d in self.diagnostics],
            "ai_used": self.ai_used,
            "warnings": list(self.warnings),
            "blocked": self.blocked,
            "parser_backend": self.parser_backend,
            "ir_module": self.ir_module,
            "validation": self.validation,
        }
