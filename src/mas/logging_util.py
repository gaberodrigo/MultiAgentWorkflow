"""Structured logging: every event goes to the DB and (optionally) the console."""
from __future__ import annotations

from rich.console import Console

from .db import Database

_LEVELS = {"debug": 10, "info": 20, "warn": 30, "error": 40}

_STYLE = {
    "debug": "dim",
    "info": "cyan",
    "warn": "yellow",
    "error": "bold red",
}


class EventLogger:
    """Writes structured events to the `logs` table and mirrors them to the console."""

    def __init__(self, db: Database, console: Console | None = None, level: str = "info", quiet: bool = False):
        self.db = db
        self.console = console or Console()
        self.threshold = _LEVELS.get(level, 20)
        self.quiet = quiet

    def log(
        self,
        event: str,
        *,
        project_id: int | None = None,
        task_id: int | None = None,
        agent_id: str | None = None,
        level: str = "info",
        content: str | None = None,
        echo: bool = True,
    ) -> None:
        self.db.log(
            event,
            project_id=project_id,
            task_id=task_id,
            agent_id=agent_id,
            level=level,
            content=content,
        )
        if echo and not self.quiet and _LEVELS.get(level, 20) >= self.threshold:
            who = f"[{agent_id}]" if agent_id else ""
            style = _STYLE.get(level, "white")
            line = f"[{style}]{level.upper():5}[/] {who} {event}"
            if content and level in ("warn", "error"):
                line += f" — {content[:200]}"
            self.console.print(line)

    def info(self, event: str, **kw):
        self.log(event, level="info", **kw)

    def warn(self, event: str, **kw):
        self.log(event, level="warn", **kw)

    def error(self, event: str, **kw):
        self.log(event, level="error", **kw)

    def debug(self, event: str, **kw):
        self.log(event, level="debug", **kw)
