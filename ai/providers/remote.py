"""Optional remote AI provider contract (strictly opt-in, no embedded secrets)."""

from __future__ import annotations

from engine.diagnostics.errors import AIProviderError

from .base import AIProvider, AIProviderKind, AIResponse


class RemoteAIProvider(AIProvider):
    """Opt-in remote provider contract. Never sends code automatically."""

    def __init__(self, provider_name: str = "remote-opt-in", model_name: str | None = None) -> None:
        self._provider_name = provider_name
        self._model_name = model_name

    @property
    def provider_id(self) -> str:
        return self._provider_name

    @property
    def kind(self) -> AIProviderKind:
        return AIProviderKind.REMOTE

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
        if not user_confirmed_remote:
            raise AIProviderError(
                "Envoi vers un fournisseur IA distant refusé sans confirmation explicite de l'utilisateur.",
                provider_id=self.provider_id,
            )
        return AIResponse(
            status="unavailable",
            content=None,
            structured_payload=None,
            confidence=None,
            uncertainties=(
                "Aucun appel réseau distant n'est implémenté en Phase 0. "
                "Les clés API devront être injectées via variables d'environnement.",
            ),
            metadata={"model": self._model_name, "remote_transfer_occurred": False},
        )
