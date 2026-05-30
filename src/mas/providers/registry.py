"""Resolves providers by name and applies per-agent fallback."""
from __future__ import annotations

from dataclasses import dataclass

from ..models import ModelConfig
from ..settings import Settings, get_settings
from .base import Provider, ProviderError
from .ollama_provider import DEFAULT_EMBED_MODEL, OllamaProvider
from .openai_compatible import OpenAICompatibleProvider


@dataclass
class GenerationResult:
    text: str
    provider_used: str
    failed_over: bool = False


class ProviderRegistry:
    def __init__(self, settings: Settings | None = None):
        s = settings or get_settings()
        self.settings = s
        self._providers: dict[str, Provider] = {
            "ollama": OllamaProvider(s.ollama_host),
            "openai_compatible": OpenAICompatibleProvider(s.openai_base_url, s.openai_api_key),
        }

    def get(self, name: str) -> Provider:
        if name not in self._providers:
            raise ProviderError(f"unknown provider {name!r}")
        return self._providers[name]

    def generate(self, system: str, user: str, model: ModelConfig) -> GenerationResult:
        """Try the primary provider; on ProviderError, try the configured fallback."""
        primary = self.get(model.provider)
        try:
            text = primary.generate(system, user, model)
            return GenerationResult(text=text, provider_used=model.provider)
        except ProviderError:
            if not model.fallback_provider:
                raise
            fb = self.get(model.fallback_provider)
            fb_model = model.model_copy(
                update={
                    "provider": model.fallback_provider,
                    "name": model.fallback_name or model.name,
                }
            )
            text = fb.generate(system, user, fb_model)
            return GenerationResult(
                text=text, provider_used=model.fallback_provider, failed_over=True
            )

    def embed(self, text: str, model: str = DEFAULT_EMBED_MODEL) -> list[float]:
        # Embeddings always go through Ollama's local nomic-embed-text by default.
        return self.get("ollama").embed(text, model)
