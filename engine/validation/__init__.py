"""Validation contracts for translated code (no direct execution in process)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from engine.diagnostics.models import Diagnostic


@dataclass(frozen=True)
class ValidationRequest:
    """Request to validate generated code against syntax/contract rules."""

    language_id: str
    file_path: str
    content: str
    run_in_sandbox: bool = False


@dataclass(frozen=True)
class ValidationReport:
    """Outcome of a syntax or sandboxed functional validation check."""

    status: str  # unavailable | passed | failed | skipped
    language_id: str
    message: str
    syntax_valid: bool | None = None
    functional_valid: bool | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "language_id": self.language_id,
            "message": self.message,
            "syntax_valid": self.syntax_valid,
            "functional_valid": self.functional_valid,
            "diagnostics": [d.to_dict() for d in self.diagnostics],
            "metadata": dict(self.metadata),
        }
