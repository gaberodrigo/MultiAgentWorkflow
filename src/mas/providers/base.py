"""Provider interface. A provider turns messages into text and text into vectors."""
from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import ModelConfig


class ProviderError(RuntimeError):
    """Raised on transport / API errors so the agent layer can classify them."""


class Provider(ABC):
    name: str = "base"

    @abstractmethod
    def generate(self, system: str, user: str, model: ModelConfig) -> str:
        """Return the assistant's text for a single-turn system+user prompt."""

    @abstractmethod
    def embed(self, text: str, model: str) -> list[float]:
        """Return an embedding vector for the given text."""
