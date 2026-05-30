"""Maps tool names (from agent config) to instances. Agents only see granted tools."""
from __future__ import annotations

from .base import Tool, ToolContext
from .file_io import FileIOTool
from .local_docs import LocalDocsTool
from .web_search import WebSearchTool

_REGISTRY: dict[str, Tool] = {
    LocalDocsTool.name: LocalDocsTool(),
    FileIOTool.name: FileIOTool(),
    WebSearchTool.name: WebSearchTool(),
}


def get_tool(name: str) -> Tool:
    if name not in _REGISTRY:
        raise KeyError(f"unknown tool {name!r}")
    return _REGISTRY[name]


def available_tools() -> list[str]:
    return sorted(_REGISTRY)


__all__ = ["get_tool", "available_tools", "ToolContext"]
