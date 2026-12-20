"""The only door to a provider: activation, permission, confirmation and deadline."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ai.providers import AIConfig, AIProvider, AIProviderKind, AIResponse, DisabledAIProvider, create_provider
from engine.diagnostics.errors import AIProviderError


class AIOrchestrator:
    """Coordinates optional AI calls while keeping the core engine independent."""

    def __init__(self, config: AIConfig | None = None, provider: AIProvider | None = None) -> None:
        self._config = config or AIConfig()
        self._provider = provider or DisabledAIProvider()

    @classmethod
    def from_settings(cls, settings: dict[str, Any]) -> AIOrchestrator:
        provider = create_provider(str(settings.get("ai_provider")), settings.get("ai_endpoint") or None, settings.get("ai_model") or None)
        return cls(AIConfig(
            enabled=settings.get("ai_enabled") is True,
            provider_id=provider.provider_id,
            provider_kind=provider.kind,
            allow_remote_upload=settings.get("allow_remote_ai") is True,
            timeout_seconds=float(settings.get("ai_timeout_seconds") or 300),
            endpoint_url=settings.get("ai_endpoint") or None,
            model_name=settings.get("ai_model") or None,
            history_enabled=settings.get("ai_history") is not False,
        ), provider)

    @property
    def config(self) -> AIConfig:
        return self._config

    @property
    def provider(self) -> AIProvider:
        return self._provider

    @property
    def is_enabled(self) -> bool:
        return self._config.enabled and self._provider.kind != AIProviderKind.DISABLED

    def destination(self) -> tuple[bool, str]:
        """Where a request would go. Refuses a remote one that the settings do not allow."""
        if not self.is_enabled:
            raise AIProviderError("L'assistance IA est désactivée.", provider_id=self._provider.provider_id, code="AI_DISABLED")
        remote, host = self._provider.destination()
        if remote and not self._config.allow_remote_upload:
            raise AIProviderError(
                f"Ce modèle envoie les données à {host}. Les envois distants ne sont pas autorisés dans les paramètres.",
                provider_id=self._provider.provider_id, code="AI_REMOTE_FORBIDDEN",
            )
        return remote, host

    def request_structured(
        self,
        prompt: str,
        *,
        system: str = "",
        schema: dict[str, Any] | None = None,
        user_confirmed_remote: bool = False,
        should_cancel: Callable[[], bool] = lambda: False,
    ) -> AIResponse:
        if not self.is_enabled:
            return AIResponse("disabled", None)
        issues = self._config.validate()
        if issues:
            raise AIProviderError(" ".join(issues), provider_id=self._provider.provider_id, code="AI_NOT_CONFIGURED")
        remote, host = self.destination()
        if remote and not user_confirmed_remote:
            raise AIProviderError(
                f"Envoi à {host} refusé : il n'a pas été confirmé.", provider_id=self._provider.provider_id, code="AI_REMOTE_NOT_CONFIRMED"
            )
        return self._provider.complete_structured(
            prompt, system=system, schema=schema, timeout_seconds=self._config.timeout_seconds,
            user_confirmed_remote=user_confirmed_remote, should_cancel=should_cancel,
        )
