"""Any service speaking the common `/chat/completions` protocol, local or remote.

Local examples: llama.cpp, LM Studio, vLLM. A remote service is optional, needs
https, an explicit permission and a confirmation for each request. The key comes
from the environment only.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from engine.diagnostics.errors import AIProviderError

from .base import AIProposalTrace, AIProvider, AIProviderKind, AIResponse, ModelInfo, ProviderStatus
from .http import check_endpoint, is_loopback, read_json, request

KEY_VARIABLE = "CODETRANSLATOR_AI_API_KEY"


class CompatibleProvider(AIProvider):
    def __init__(self, endpoint_url: str | None = None, model_name: str | None = None) -> None:
        self.endpoint = (endpoint_url or "").rstrip("/")
        self.model_name = model_name

    @property
    def provider_id(self) -> str:
        return "compatible"

    @property
    def kind(self) -> AIProviderKind:
        return AIProviderKind.LOCAL if is_loopback(self.endpoint) else AIProviderKind.REMOTE

    def _problem(self) -> str | None:
        if not self.endpoint:
            return "Aucune adresse n'est configurée."
        try:
            check_endpoint(self.endpoint, self.provider_id)
        except AIProviderError as exc:
            return str(exc)
        if not self.model_name:
            return "Aucun modèle n'est configuré."
        if self.kind is AIProviderKind.REMOTE and not os.environ.get(KEY_VARIABLE):
            return f"La clé est absente : définissez la variable {KEY_VARIABLE} avant de lancer CodeTranslator."
        return None

    def status(self) -> ProviderStatus:
        problem = self._problem()
        remote = self.kind is AIProviderKind.REMOTE
        if problem is None and not remote:
            try:
                with request(self.provider_id, "GET", f"{self.endpoint}/models", timeout=5) as response:
                    read_json(response)
            except AIProviderError as exc:
                problem = f"Le service local ne répond pas. {exc}"
        models = (ModelInfo(self.model_name, remote, urlsplit(self.endpoint).hostname if remote else None),) if self.model_name and self.endpoint else ()
        ready = "Configuré. Le service n'est pas contacté avant votre confirmation." if remote else "Prêt."
        return ProviderStatus(self.provider_id, self.kind, problem is None, problem or ready, self.endpoint or None, models)

    def destination(self) -> tuple[bool, str]:
        if problem := self._problem():
            raise AIProviderError(problem, provider_id=self.provider_id, code="AI_NOT_CONFIGURED")
        return self.kind is AIProviderKind.REMOTE, urlsplit(self.endpoint).hostname or ""

    def complete_structured(
        self, prompt: str, *, system: str = "", schema: dict[str, Any] | None = None, timeout_seconds: float = 300.0,
        user_confirmed_remote: bool = False, should_cancel: Callable[[], bool] = lambda: False,
    ) -> AIResponse:
        remote, host = self.destination()
        if remote and not user_confirmed_remote:
            raise AIProviderError(f"Ce service envoie les données à {host}. Envoi refusé sans confirmation.", provider_id=self.provider_id, code="AI_REMOTE_NOT_CONFIRMED")
        body: dict[str, Any] = {
            "model": self.model_name, "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        }
        if schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}
        key = os.environ.get(KEY_VARIABLE)
        headers = {"Authorization": f"Bearer {key}"} if key and remote else {}
        started = time.monotonic()
        with request(
            self.provider_id, "POST", f"{self.endpoint}/chat/completions", body, headers=headers, timeout=timeout_seconds, should_cancel=should_cancel
        ) as response:
            answer = read_json(response)
        choices = answer.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
        content = (choice.get("message") or {}).get("content")
        if not isinstance(content, str) or choice.get("finish_reason") not in ("stop", None):
            raise AIProviderError("La réponse est incomplète.", provider_id=self.provider_id, code="AI_INCOMPLETE")
        usage = answer.get("usage") or {}
        return AIResponse("ok", content, AIProposalTrace(
            self.provider_id, self.kind.value, self.model_name, round((time.monotonic() - started) * 1000), remote, host if remote else None,
            usage.get("prompt_tokens"), usage.get("completion_tokens"),
        ))
