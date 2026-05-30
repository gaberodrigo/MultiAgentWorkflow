"""Tool interface. Tools are granted per-agent (scoped) via config."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..db import Database
    from ..providers.registry import ProviderRegistry
    from ..settings import Settings


@dataclass
class ToolContext:
    db: "Database"
    registry: "ProviderRegistry"
    settings: "Settings"
    project_id: int | None = None
    agent_id: str | None = None


class Tool(ABC):
    name: str = "tool"
    description: str = ""

    @abstractmethod
    def run(self, query: str, ctx: ToolContext) -> str:
        """Execute the tool and return a text result for the agent to read."""
