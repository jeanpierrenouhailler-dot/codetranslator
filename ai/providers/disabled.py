"""Default disabled AI provider ensuring zero network or model calls."""

from __future__ import annotations

from .base import AIProvider, AIProviderKind, AIResponse


class DisabledAIProvider(AIProvider):
    """Explicit no-op provider used when AI is disabled."""

    @property
    def provider_id(self) -> str:
        return "disabled"

    @property
    def kind(self) -> AIProviderKind:
        return AIProviderKind.DISABLED

    @property
    def is_available(self) -> bool:
        return False

    def complete_structured(
        self,
        prompt: str,
        *,
        expected_keys: tuple[str, ...] = (),
        timeout_seconds: float = 30.0,
        user_confirmed_remote: bool = False,
    ) -> AIResponse:
        return AIResponse(
            status="disabled",
            content=None,
            structured_payload=None,
            confidence=None,
            uncertainties=("L'assistance IA est désactivée dans la configuration.",),
            error_message=None,
        )
