"""Default provider: no network and no model call."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .base import AIProvider, AIProviderKind, AIResponse, ProviderStatus


class DisabledAIProvider(AIProvider):
    @property
    def provider_id(self) -> str:
        return "disabled"

    @property
    def kind(self) -> AIProviderKind:
        return AIProviderKind.DISABLED

    def status(self) -> ProviderStatus:
        return ProviderStatus("disabled", self.kind, False, "L'assistance IA est désactivée.")

    def destination(self) -> tuple[bool, str]:
        return False, ""

    def complete_structured(
        self, prompt: str, *, system: str = "", schema: dict[str, Any] | None = None, timeout_seconds: float = 300.0,
        user_confirmed_remote: bool = False, should_cancel: Callable[[], bool] = lambda: False,
    ) -> AIResponse:
        return AIResponse("disabled", None)
