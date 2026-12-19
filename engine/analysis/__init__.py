"""Code analysis contracts for syntax and semantic passes."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from engine.diagnostics.models import Diagnostic
from engine.ir.schema import IRModule


@dataclass(frozen=True)
class AnalysisRequest:
    """Input payload for a source code analysis request."""

    source_language: str
    file_path: str
    content: str
    include_semantics: bool = True


@dataclass(frozen=True)
class AnalysisResult:
    """Structured result of syntax/semantic analysis (or explicit unavailable state)."""

    status: str  # unavailable | experimental | completed | error
    source_language: str
    file_path: str
    message: str
    ir_module: IRModule | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "source_language": self.source_language,
            "file_path": self.file_path,
            "message": self.message,
            "ir_module": self.ir_module.to_dict() if self.ir_module else None,
            "diagnostics": [d.to_dict() for d in self.diagnostics],
            "metadata": dict(self.metadata),
        }
