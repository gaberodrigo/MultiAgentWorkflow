"""Local Ollama provider via its REST API (no vendor SDK)."""
from __future__ import annotations

import httpx

from ..models import ModelConfig
from .base import Provider, ProviderError

DEFAULT_EMBED_MODEL = "nomic-embed-text"


class OllamaProvider(Provider):
    name = "ollama"

    def __init__(self, host: str, timeout: float = 300.0):
        self.host = host.rstrip("/")
        self.timeout = timeout

    def generate(self, system: str, user: str, model: ModelConfig) -> str:
        options: dict = {"temperature": model.temperature}
        if model.num_predict is not None:
            options["num_predict"] = model.num_predict
        payload = {
            "model": model.name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "options": options,
        }
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(f"{self.host}/api/chat", json=payload)
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"ollama HTTP {exc.response.status_code}: {exc.response.text[:200]}") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"ollama transport error: {exc}") from exc
        return (data.get("message") or {}).get("content", "")

    def embed(self, text: str, model: str = DEFAULT_EMBED_MODEL) -> list[float]:
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    f"{self.host}/api/embeddings",
                    json={"model": model, "prompt": text},
                )
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            raise ProviderError(f"ollama embed error: {exc}") from exc
        return data.get("embedding", [])
