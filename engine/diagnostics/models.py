"""Structured diagnostic models with source locations and serialization."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class DiagnosticSeverity(str, Enum):
    """Severity level of a diagnostic message."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    FATAL = "fatal"


@dataclass(frozen=True)
class SourcePosition:
    """1-based line and column position within a source file."""

    line: int
    column: int

    def validate(self) -> list[str]:
        errors: list[str] = []
        if self.line < 1:
            errors.append(f"SourcePosition.line must be >= 1, got {self.line}")
        if self.column < 1:
            errors.append(f"SourcePosition.column must be >= 1, got {self.column}")
        return errors

    def to_dict(self) -> dict[str, int]:
        return {"line": self.line, "column": self.column}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SourcePosition:
        return cls(line=int(data["line"]), column=int(data["column"]))


@dataclass(frozen=True)
class SourceLocation:
    """Exact span of an element in a source file."""

    file_path: str
    start: SourcePosition
    end: SourcePosition
    language_id: str | None = None

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.file_path or "\x00" in self.file_path:
            errors.append("SourceLocation.file_path must be a non-empty string without null bytes")
        errors.extend(self.start.validate())
        errors.extend(self.end.validate())
        if (self.end.line, self.end.column) < (self.start.line, self.start.column):
            errors.append("SourceLocation.end must not precede start")
        return errors

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "file_path": self.file_path,
            "start": self.start.to_dict(),
            "end": self.end.to_dict(),
        }
        if self.language_id is not None:
            payload["language_id"] = self.language_id
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SourceLocation:
        return cls(
            file_path=str(data["file_path"]),
            start=SourcePosition.from_dict(data["start"]),
            end=SourcePosition.from_dict(data["end"]),
            language_id=data.get("language_id"),
        )


@dataclass(frozen=True)
class Diagnostic:
    """Single structured diagnostic entry emitted by the engine or adapters."""

    code: str
    message: str
    severity: DiagnosticSeverity
    source: str = "engine"
    location: SourceLocation | None = None
    hint: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "severity": self.severity.value,
            "source": self.source,
        }
        if self.location is not None:
            payload["location"] = self.location.to_dict()
        if self.hint is not None:
            payload["hint"] = self.hint
        if self.metadata:
            payload["metadata"] = dict(self.metadata)
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Diagnostic:
        loc_raw = data.get("location")
        return cls(
            code=str(data["code"]),
            message=str(data["message"]),
            severity=DiagnosticSeverity(data["severity"]),
            source=str(data.get("source", "engine")),
            location=SourceLocation.from_dict(loc_raw) if loc_raw is not None else None,
            hint=data.get("hint"),
            metadata=dict(data.get("metadata", {})),
        )


class DiagnosticBag:
    """Mutable collector for diagnostics during analysis, IR validation, or translation."""

    def __init__(self, initial: list[Diagnostic] | None = None) -> None:
        self._items: list[Diagnostic] = list(initial or [])

    def add(self, diagnostic: Diagnostic) -> None:
        self._items.append(diagnostic)

    def add_error(
        self,
        code: str,
        message: str,
        *,
        source: str = "engine",
        location: SourceLocation | None = None,
        hint: str | None = None,
    ) -> None:
        self.add(
            Diagnostic(
                code=code,
                message=message,
                severity=DiagnosticSeverity.ERROR,
                source=source,
                location=location,
                hint=hint,
            )
        )

    def add_warning(
        self,
        code: str,
        message: str,
        *,
        source: str = "engine",
        location: SourceLocation | None = None,
        hint: str | None = None,
    ) -> None:
        self.add(
            Diagnostic(
                code=code,
                message=message,
                severity=DiagnosticSeverity.WARNING,
                source=source,
                location=location,
                hint=hint,
            )
        )

    @property
    def items(self) -> tuple[Diagnostic, ...]:
        return tuple(self._items)

    @property
    def has_errors(self) -> bool:
        return any(
            d.severity in (DiagnosticSeverity.ERROR, DiagnosticSeverity.FATAL)
            for d in self._items
        )

    def to_list(self) -> list[dict[str, Any]]:
        return [d.to_dict() for d in self._items]
