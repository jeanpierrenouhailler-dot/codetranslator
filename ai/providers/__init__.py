"""AI providers. Add one by implementing AIProvider and listing it in `create_provider`."""

from .base import AIConfig, AIProposalTrace, AIProvider, AIProviderKind, AIResponse, ModelInfo, ProviderStatus
from .compatible import CompatibleProvider
from .disabled import DisabledAIProvider
from .ollama import OllamaProvider

__all__ = [
    "AIConfig", "AIProposalTrace", "AIProvider", "AIProviderKind", "AIResponse", "CompatibleProvider", "DisabledAIProvider", "ModelInfo",
    "OllamaProvider", "ProviderStatus", "create_provider",
]


def create_provider(provider_id: str, endpoint_url: str | None = None, model_name: str | None = None) -> AIProvider:
    providers = {"ollama": OllamaProvider, "compatible": CompatibleProvider}
    if provider_id not in providers:
        return DisabledAIProvider()
    return providers[provider_id](endpoint_url, model_name)
