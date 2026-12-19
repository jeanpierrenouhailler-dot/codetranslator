"""Provider-independent AI interfaces and configuration contracts."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class AIProviderKind(str, Enum):
    DISABLED = "disabled"
    LOCAL = "local"
    REMOTE = "remote"


@dataclass(frozen=True)
class AIConfig:
    """Runtime AI configuration. Remote calls are strictly forbidden unless explicitly enabled."""

    enabled: bool = False
    provider_id: str = "disabled"
    provider_kind: AIProviderKind = AIProviderKind.DISABLED
    allow_remote_upload: bool = False
    timeout_seconds: float = 30.0
    max_retries: int = 0
    endpoint_url: str | None = None
    model_name: str | None = None

    def validate(self) -> list[str]:
        issues: list[str] = []
        if self.timeout_seconds <= 0:
            issues.append("timeout_seconds must be positive")
        if self.max_retries < 0:
            issues.append("max_retries cannot be negative")
        if self.provider_kind == AIProviderKind.REMOTE and self.enabled and not self.allow_remote_upload:
            issues.append(
                "Remote AI provider requires explicit allow_remote_upload=True confirmation"
            )
        return issues


@dataclass(frozen=True)
class AIProposalTrace:
    """Traceability record for any AI-assisted proposal."""

    provider_id: str
    provider_kind: str
    model_name: str | None
    request_id: str
    duration_ms: float
    uncertainty_notes: tuple[str, ...] = ()
    remote_transfer_occurred: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "provider_kind": self.provider_kind,
            "model_name": self.model_name,
            "request_id": self.request_id,
            "duration_ms": self.duration_ms,
            "uncertainty_notes": list(self.uncertainty_notes),
            "remote_transfer_occurred": self.remote_transfer_occurred,
        }


@dataclass(frozen=True)
class AIResponse:
    """Structured validated response returned by an AIProvider."""

    status: str  # disabled | unavailable | ok | error
    content: str | None
    structured_payload: dict[str, Any] | None
    confidence: float | None
    uncertainties: tuple[str, ...] = ()
    trace: AIProposalTrace | None = None
    error_message: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "content": self.content,
            "structured_payload": self.structured_payload,
            "confidence": self.confidence,
            "uncertainties": list(self.uncertainties),
            "trace": self.trace.to_dict() if self.trace else None,
            "error_message": self.error_message,
            "metadata": dict(self.metadata),
        }


class AIProvider(ABC):
    """Abstract interface implemented by disabled, local, and remote AI providers."""

    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Stable provider identifier."""

    @property
    @abstractmethod
    def kind(self) -> AIProviderKind:
        """Whether the provider is disabled, local, or remote."""

    @property
    @abstractmethod
    def is_available(self) -> bool:
        """True only if configured and ready to accept explicit user requests."""

    @abstractmethod
    def complete_structured(
        self,
        prompt: str,
        *,
        expected_keys: tuple[str, ...] = (),
        timeout_seconds: float = 30.0,
        user_confirmed_remote: bool = False,
    ) -> AIResponse:
        """Produce a structured response while honoring timeout and privacy policies."""
