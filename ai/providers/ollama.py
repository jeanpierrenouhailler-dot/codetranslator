"""Ollama, the first local provider.

Ollama also offers "cloud" models: they are listed by the local service but run on
a remote host. Those count as remote transfers, with the same confirmations.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from engine.diagnostics.errors import AIProviderError

from .base import AIProposalTrace, AIProvider, AIProviderKind, AIResponse, ModelInfo, ProviderStatus
from .http import MAX_ANSWER, is_loopback, read_json, request

DEFAULT_ENDPOINT = "http://127.0.0.1:11434"
MAX_CONTEXT = 32_768
OUTPUT_TOKENS = 4_096


class OllamaProvider(AIProvider):
    def __init__(self, endpoint_url: str | None = None, model_name: str | None = None) -> None:
        self.endpoint = (endpoint_url or DEFAULT_ENDPOINT).rstrip("/")
        self.model_name = model_name

    @property
    def provider_id(self) -> str:
        return "ollama"

    @property
    def kind(self) -> AIProviderKind:
        return AIProviderKind.LOCAL if is_loopback(self.endpoint) else AIProviderKind.REMOTE

    def _models(self) -> tuple[ModelInfo, ...]:
        with request(self.provider_id, "GET", f"{self.endpoint}/api/tags", timeout=5) as response:
            listed = read_json(response).get("models") or []
        models = []
        for item in listed:
            host = item.get("remote_host")
            relayed = bool(host or item.get("remote_model")) or _cloud_name(str(item.get("name", "")))
            remote = relayed or self.kind is AIProviderKind.REMOTE
            models.append(ModelInfo(
                str(item["name"]), remote, (urlsplit(host).hostname if host else "ollama.com" if relayed else urlsplit(self.endpoint).hostname) if remote else None,
                None if relayed else item.get("size"), (item.get("details") or {}).get("parameter_size") or None,
            ))
        return tuple(sorted(models, key=lambda m: (m.remote, m.name)))

    def status(self) -> ProviderStatus:
        if self.kind is AIProviderKind.REMOTE:
            return ProviderStatus(self.provider_id, self.kind, bool(self.model_name), "Ollama sur une autre machine : non contacté sans votre accord.", self.endpoint)
        try:
            models = self._models()
        except (AIProviderError, KeyError, TypeError) as exc:
            return ProviderStatus(self.provider_id, self.kind, False, f"Ollama ne répond pas. {exc}", self.endpoint)
        if not models:
            return ProviderStatus(self.provider_id, self.kind, False, "Ollama fonctionne, mais aucun modèle n'est installé.", self.endpoint)
        if not self.model_name:
            return ProviderStatus(self.provider_id, self.kind, False, "Choisissez un modèle.", self.endpoint, models)
        if not any(m.name == self.model_name for m in models):
            return ProviderStatus(self.provider_id, self.kind, False, f"Le modèle {self.model_name} n'est pas installé.", self.endpoint, models)
        return ProviderStatus(self.provider_id, self.kind, True, "Prêt.", self.endpoint, models)

    def destination(self) -> tuple[bool, str]:
        host = urlsplit(self.endpoint).hostname or ""
        if self.kind is AIProviderKind.REMOTE:
            return True, host
        model = next((m for m in self._models() if m.name == self.model_name), None)
        if model is None:
            raise AIProviderError(f"Le modèle {self.model_name or '(aucun)'} n'est pas installé.", provider_id=self.provider_id, code="AI_NOT_CONFIGURED")
        return (True, model.remote_host or "inconnu") if model.remote else (False, host)

    def complete_structured(
        self, prompt: str, *, system: str = "", schema: dict[str, Any] | None = None, timeout_seconds: float = 300.0,
        user_confirmed_remote: bool = False, should_cancel: Callable[[], bool] = lambda: False,
    ) -> AIResponse:
        remote, host = self.destination()  # checked again here: the model may have been replaced
        if remote and not user_confirmed_remote:
            raise AIProviderError(f"Ce modèle envoie les données à {host}. Envoi refusé sans confirmation.", provider_id=self.provider_id, code="AI_REMOTE_NOT_CONFIRMED")
        # A small model can repeat itself without end: the room given depends on what it has to write.
        output = min(OUTPUT_TOKENS, 1_200 + len(prompt.encode()))
        estimated = len((system + prompt).encode()) // 3 + output
        if estimated > MAX_CONTEXT:
            raise AIProviderError("Les éléments à traduire sont trop longs pour une seule demande.", provider_id=self.provider_id, code="AI_TOO_LARGE")
        body: dict[str, Any] = {
            "model": self.model_name, "stream": True,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "options": {"temperature": 0, "seed": 1, "num_ctx": max(8_192, estimated), "num_predict": output},
        }
        if schema is not None:
            body["format"] = schema
        started = time.monotonic()
        parts: list[str] = []
        last: dict[str, Any] = {}
        size = 0
        with request(self.provider_id, "POST", f"{self.endpoint}/api/chat", body, timeout=timeout_seconds, should_cancel=should_cancel) as response:
            for line in response:
                size += len(line)
                if size > MAX_ANSWER:
                    raise ValueError("réponse trop volumineuse")
                event = json.loads(line)
                if event.get("error"):
                    raise ValueError(str(event["error"])[:300])
                parts.append((event.get("message") or {}).get("content") or "")
                if event.get("done"):
                    last = event
        if last.get("done_reason") != "stop":
            raise AIProviderError(
                "La réponse est incomplète : le modèle a atteint sa limite de longueur." if last.get("done_reason") == "length" else "La réponse s'est interrompue.",
                provider_id=self.provider_id, code="AI_INCOMPLETE",
            )
        return AIResponse("ok", "".join(parts), AIProposalTrace(
            self.provider_id, self.kind.value, self.model_name, round((time.monotonic() - started) * 1000), remote, host if remote else None,
            last.get("prompt_eval_count"), last.get("eval_count"),
        ))


def _cloud_name(name: str) -> bool:
    tag = name.rpartition(":")[2] if ":" in name else name
    return tag == "cloud" or tag.endswith("-cloud")
