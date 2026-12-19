"""AI orchestrator enforcing opt-in privacy, timeouts, and structured validation."""

from __future__ import annotations

from ai.providers.base import AIConfig, AIProvider, AIProviderKind, AIResponse
from ai.providers.disabled import DisabledAIProvider
from engine.diagnostics.errors import AIProviderError


class AIOrchestrator:
    """Coordinates optional AI calls while keeping core engine independent."""

    def __init__(self, config: AIConfig | None = None, provider: AIProvider | None = None) -> None:
        self._config = config or AIConfig()
        self._provider = provider or DisabledAIProvider()

    @property
    def config(self) -> AIConfig:
        return self._config

    @property
    def is_enabled(self) -> bool:
        return self._config.enabled and self._provider.kind != AIProviderKind.DISABLED

    def request_structured(
        self,
        prompt: str,
        *,
        expected_keys: tuple[str, ...] = (),
        user_confirmed_remote: bool = False,
    ) -> AIResponse:
        if not self.is_enabled:
            return DisabledAIProvider().complete_structured(prompt)

        issues = self._config.validate()
        if issues:
            raise AIProviderError("; ".join(issues), provider_id=self._provider.provider_id)

        if self._provider.kind == AIProviderKind.REMOTE and not (
            self._config.allow_remote_upload and user_confirmed_remote
        ):
            raise AIProviderError(
                "Transfert automatique vers un fournisseur distant interdit par la politique de confidentialité.",
                provider_id=self._provider.provider_id,
            )

        response = self._provider.complete_structured(
            prompt,
            expected_keys=expected_keys,
            timeout_seconds=self._config.timeout_seconds,
            user_confirmed_remote=user_confirmed_remote,
        )

        if response.status == "ok" and expected_keys:
            payload = response.structured_payload or {}
            missing = [k for k in expected_keys if k not in payload]
            if missing:
                raise AIProviderError(
                    f"Réponse IA structurée invalide : clés manquantes {missing}",
                    provider_id=self._provider.provider_id,
                )
        return response
