"""Translation orchestration contracts (explicitly decoupled from UI and AI)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from engine.diagnostics.models import Diagnostic


@dataclass(frozen=True)
class TranslationRequest:
    """Request to analyze or preview translation between two languages."""

    source_language: str
    target_language: str
    file_path: str
    content: str
    use_ai: bool = False
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TranslationResult:
    """Structured translation output preserving explicit unavailability in Phase 0."""

    status: str  # unavailable | not_implemented | error | experimental
    source_language: str
    target_language: str
    message: str
    translated_code: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    ai_used: bool = False
    warnings: tuple[str, ...] = ()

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
        }
