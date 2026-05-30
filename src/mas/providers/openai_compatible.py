"""Generic OpenAI-compatible provider (OpenRouter, Groq, Together, OpenAI, ...).

Configured purely via base_url + api_key, so a single adapter targets any of them.
"""
from __future__ import annotations

import httpx

from ..models import ModelConfig
from .base import Provider, ProviderError


class OpenAICompatibleProvider(Provider):
    name = "openai_compatible"

    def __init__(self, base_url: str | None, api_key: str | None, timeout: float = 120.0):
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _ensure_configured(self) -> None:
        if not self.base_url or not self.api_key:
            raise ProviderError(
                "openai_compatible provider is not configured "
                "(set OPENAI_BASE_URL and OPENAI_API_KEY)"
            )

    def generate(self, system: str, user: str, model: ModelConfig) -> str:
        self._ensure_configured()
        payload = {
            "model": model.name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": model.temperature,
        }
        if model.num_predict is not None:
            payload["max_tokens"] = model.num_predict
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    f"{self.base_url}/chat/completions", json=payload, headers=headers
                )
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPStatusError as exc:
            raise ProviderError(
                f"openai_compatible HTTP {exc.response.status_code}: {exc.response.text[:200]}"
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"openai_compatible transport error: {exc}") from exc
        return data["choices"][0]["message"]["content"]

    def embed(self, text: str, model: str) -> list[float]:
        self._ensure_configured()
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    f"{self.base_url}/embeddings",
                    json={"model": model, "input": text},
                    headers=headers,
                )
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            raise ProviderError(f"openai_compatible embed error: {exc}") from exc
        return data["data"][0]["embedding"]
