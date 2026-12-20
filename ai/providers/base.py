"""Provider-independent AI interfaces and configuration contracts."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import asdict, dataclass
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
    timeout_seconds: float = 300.0
    endpoint_url: str | None = None
    model_name: str | None = None
    history_enabled: bool = True

    def validate(self) -> list[str]:
        issues: list[str] = []
        if self.timeout_seconds <= 0:
            issues.append("Le délai doit être positif.")
        if self.provider_kind == AIProviderKind.REMOTE and self.enabled and not self.allow_remote_upload:
            issues.append("Les envois distants ne sont pas autorisés dans les paramètres.")
        return issues


@dataclass(frozen=True)
class ModelInfo:
    """A model, and where it really runs: a local service can relay to a remote one."""

    name: str
    remote: bool
    remote_host: str | None = None
    size_bytes: int | None = None
    parameters: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ProviderStatus:
    provider_id: str
    kind: AIProviderKind
    available: bool
    reason: str
    endpoint: str | None = None
    models: tuple[ModelInfo, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id, "kind": self.kind.value, "available": self.available, "reason": self.reason,
            "endpoint": self.endpoint, "models": [m.to_dict() for m in self.models],
        }


@dataclass(frozen=True)
class AIProposalTrace:
    """Who answered, when the request left, and where it went."""

    provider_id: str
    provider_kind: str
    model_name: str | None
    duration_ms: float
    remote_transfer_occurred: bool = False
    remote_host: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AIResponse:
    """Raw answer of a provider. It is never valid before it has been checked."""

    status: str  # disabled | ok
    content: str | None
    trace: AIProposalTrace | None = None


class AIProvider(ABC):
    """Interface of every provider: disabled, local or remote."""

    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Stable provider identifier."""

    @property
    @abstractmethod
    def kind(self) -> AIProviderKind:
        """Where the service itself runs. See `destination` for a given model."""

    @abstractmethod
    def status(self) -> ProviderStatus:
        """Availability. A remote service is never contacted for this."""

    @abstractmethod
    def destination(self) -> tuple[bool, str]:
        """(does the configured model receive data outside this computer, host name)."""

    @abstractmethod
    def complete_structured(
        self,
        prompt: str,
        *,
        system: str = "",
        schema: dict[str, Any] | None = None,
        timeout_seconds: float = 300.0,
        user_confirmed_remote: bool = False,
        should_cancel: Callable[[], bool] = lambda: False,
    ) -> AIResponse:
        """Return the raw answer, or raise AIProviderError."""
