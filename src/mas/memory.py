"""Scoped memory retrieval. An agent only sees context allowed by its memory_scope."""
from __future__ import annotations

import json

from .db import Database
from .models import AgentConfig

_MAX_ENTRIES = 6
_MAX_CHARS = 600


def _summarize_payload(payload_json: str) -> str:
    try:
        data = json.loads(payload_json)
    except (json.JSONDecodeError, TypeError):
        return payload_json[:_MAX_CHARS]
    result = data.get("result")
    if isinstance(result, dict):
        text = result.get("deliverable") or result.get("summary") or json.dumps(result)
    else:
        text = str(result if result is not None else data.get("objective", ""))
    return text[:_MAX_CHARS]


def build_context(db: Database, agent: AgentConfig, project_id: int) -> str:
    """Return a text block of prior work relevant to this agent's memory scope."""
    scope = agent.memory_scope

    if scope == "task":
        return ""  # task-scoped agents start fresh; the orchestrator passes inputs directly

    sql = (
        "SELECT p.payload_json, t.agent_id, t.department "
        "FROM task_packets p JOIN tasks t ON t.id = p.task_id "
        "WHERE t.project_id = ? AND p.direction = 'out' "
    )
    params: list = [project_id]

    if scope == "agent":
        sql += "AND t.agent_id = ? "
        params.append(agent.id)
    elif scope == "department" and agent.department:
        sql += "AND t.department = ? "
        params.append(agent.department)
    # scope == "project": no extra filter

    sql += "ORDER BY p.id DESC LIMIT ?"
    params.append(_MAX_ENTRIES)

    rows = db.query(sql, params)
    if not rows:
        return ""

    lines = ["Relevant prior work (most recent first):"]
    for r in rows:
        summary = _summarize_payload(r["payload_json"])
        if summary.strip():
            lines.append(f"- ({r['agent_id']}) {summary}")
    return "\n".join(lines) if len(lines) > 1 else ""
