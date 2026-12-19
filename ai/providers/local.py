"""Local AI provider contract stub (e.g., Ollama / llama.cpp — Phase 1+)."""

from __future__ import annotations

from .base import AIProvider, AIProviderKind, AIResponse


class LocalAIProvider(AIProvider):
    """Placeholder contract for a local-only inference engine. Performs no network calls in Phase 0."""

    def __init__(self, endpoint_url: str | None = None, model_name: str | None = None) -> None:
        self._endpoint_url = endpoint_url
        self._model_name = model_name

    @property
    def provider_id(self) -> str:
        return "local-stub"

    @property
    def kind(self) -> AIProviderKind:
        return AIProviderKind.LOCAL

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
            status="unavailable",
            content=None,
            structured_payload=None,
            confidence=None,
            uncertainties=(
                "Le fournisseur IA local est préparé sous forme de contrat uniquement en Phase 0.",
            ),
            metadata={"endpoint_configured": bool(self._endpoint_url), "model": self._model_name},
        )
