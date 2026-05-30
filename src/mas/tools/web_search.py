"""Web search tool — disabled by default (offline-first).

Enable by implementing a backend and wiring a key; kept as a clear, safe stub so
Research agents stay fully functional offline via the Librarian + their own knowledge.
"""
from __future__ import annotations

from .base import Tool, ToolContext


class WebSearchTool(Tool):
    name = "web_search"
    description = "Search the public web (disabled by default; offline-first build)."

    def run(self, query: str, ctx: ToolContext) -> str:
        return (
            "WEB_SEARCH: disabled in this deployment (offline-first). "
            "Rely on the Librarian (local_docs) and prior knowledge instead."
        )
