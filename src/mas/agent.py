"""The single generic Agent. Behavior is entirely driven by its AgentConfig.

run(packet) -> packet:  build prompt -> (retrieval tools) -> call provider ->
extract+validate JSON -> retry/log. The orchestrator owns delegation and review loops.
"""
from __future__ import annotations

import json
import time

from pydantic import BaseModel

from .config_loader import AgentConfig
from .db import Database
from .failure import classify, summarize
from .jsonparse import extract_json, parse_code_deliverable
from .logging_util import EventLogger
from .models import ROLE_OUTPUT_SCHEMA, Role, TaskPacket, TaskStatus
from .providers.registry import ProviderRegistry
from .settings import Settings
from .tools.base import ToolContext
from .tools.registry import get_tool

# Compact, model-friendly description of the JSON each role must emit.
ROLE_INSTRUCTIONS: dict[Role, str] = {
    Role.coordinator: (
        'Respond with ONLY one JSON object: '
        '{"brief": "<concise project brief>", '
        '"departments": [{"name": "research|development|security_qa", "why": "<reason>"}]}'
    ),
    Role.manager: (
        'Respond with ONLY one JSON object: '
        '{"summary": "<plan summary>", '
        '"subtasks": [{"to_agent": "<agent_id>", "objective": "<one narrow task>", "inputs": {}}]}. '
        "Only delegate to the worker agent ids listed in Context. Keep each subtask narrow."
    ),
    Role.worker: (
        'Respond with ONLY one JSON object: '
        '{"deliverable": "<your single deliverable>", "notes": "<optional>", '
        '"artifact_filename": "<filename if you produced a code file, else null>"}'
    ),
    Role.librarian: (
        'Respond with ONLY one JSON object: '
        '{"deliverable": "<answer grounded in the Reference material, with citations>", "notes": ""}'
    ),
    Role.reviewer: (
        'Respond with ONLY one JSON object: '
        '{"verdict": "pass|revise", '
        '"issues": [{"severity": "low|medium|high", "detail": "<problem>"}]}'
    ),
    Role.mediator: (
        'Respond with ONLY one JSON object: '
        '{"category": "prompt_error|missing_tool|model_error|api_error|unclear_scope|output_parse_error", '
        '"findings": "<root cause>", "recommendation": "<concrete fix>", "applied": false}'
    ),
    Role.monitor: (
        'Respond with ONLY one JSON object: '
        '{"category": "<observation tag>", "findings": "<health summary>", '
        '"recommendation": "<action>", "applied": false}'
    ),
    Role.innovator: (
        'Respond with ONLY one JSON object: '
        '{"category": "improvement", "findings": "<pattern across failures>", '
        '"recommendation": "<prompt/model/tool change>", "applied": false}'
    ),
    Role.synthesis: (
        'Respond with ONLY one JSON object: '
        '{"final_result": "<clean, well-structured final answer combining all department outputs>"}'
    ),
}

# Tools that retrieve reference material to inject before generation (vs. action tools).
_RETRIEVAL_TOOLS = {"local_docs", "web_search"}

# For text-mode agents, the raw output is stored under this field (by role).
_TEXT_FIELD_BY_ROLE: dict[Role, str] = {Role.synthesis: "final_result"}


class Agent:
    def __init__(
        self,
        config: AgentConfig,
        registry: ProviderRegistry,
        db: Database,
        logger: EventLogger,
        settings: Settings,
    ):
        self.config = config
        self.registry = registry
        self.db = db
        self.logger = logger
        self.settings = settings

    # -- prompt construction -------------------------------------------

    def _system_prompt(self) -> str:
        if self.config.output_mode == "text":
            return self.config.system_prompt.strip()
        instructions = ROLE_INSTRUCTIONS.get(self.config.role, "")
        return f"{self.config.system_prompt.strip()}\n\n{instructions}".strip()

    def _retrieval_context(self, packet: TaskPacket) -> str:
        blocks: list[str] = []
        ctx = ToolContext(
            db=self.db,
            registry=self.registry,
            settings=self.settings,
            project_id=packet.project_id,
            agent_id=self.config.id,
        )
        for tool_name in self.config.tools:
            if tool_name in _RETRIEVAL_TOOLS:
                try:
                    result = get_tool(tool_name).run(packet.objective, ctx)
                    blocks.append(result)
                except Exception as exc:  # noqa: BLE001 - tools must not crash the agent
                    self.logger.warn(
                        "tool_error",
                        project_id=packet.project_id,
                        task_id=packet.task_id,
                        agent_id=self.config.id,
                        content=f"{tool_name}: {exc}",
                    )
        return "\n\n".join(blocks)

    def _user_message(self, packet: TaskPacket, memory_context: str, retrieval: str) -> str:
        parts = [f"## Objective\n{packet.objective}"]
        if packet.context:
            parts.append(f"## Context\n{packet.context}")
        if packet.inputs:
            parts.append(f"## Inputs\n{json.dumps(packet.inputs, indent=2, default=str)}")
        if packet.constraints:
            parts.append("## Constraints\n" + "\n".join(f"- {c}" for c in packet.constraints))
        if memory_context:
            parts.append(f"## Prior work\n{memory_context}")
        if retrieval:
            parts.append(f"## Reference material\n{retrieval}")
        parts.append("Now produce your JSON response, and nothing else.")
        return "\n\n".join(parts)

    # -- execution ------------------------------------------------------

    def run(self, packet: TaskPacket, memory_context: str = "") -> TaskPacket:
        from .memory import build_context  # local import avoids cycle

        if not memory_context:
            memory_context = build_context(self.db, self.config, packet.project_id)

        if packet.task_id is not None:
            self.db.save_packet(packet.task_id, "in", packet.model_dump())
            self.db.update_task(packet.task_id, status="running")

        retrieval = self._retrieval_context(packet)
        system = self._system_prompt()
        user = self._user_message(packet, memory_context, retrieval)
        schema = ROLE_OUTPUT_SCHEMA.get(self.config.role)

        self.logger.info(
            "agent_start",
            project_id=packet.project_id,
            task_id=packet.task_id,
            agent_id=self.config.id,
            content=packet.objective,
        )

        max_attempts = self.config.retry.max_attempts
        last_exc: Exception | None = None

        for attempt in range(1, max_attempts + 1):
            packet.attempts = attempt
            if packet.task_id is not None:
                self.db.update_task(packet.task_id, attempts=attempt)
            try:
                gen = self.registry.generate(system, user, self.config.model)
                if gen.failed_over:
                    self.logger.warn(
                        "provider_failover",
                        project_id=packet.project_id,
                        task_id=packet.task_id,
                        agent_id=self.config.id,
                        content=f"used fallback {gen.provider_used}",
                    )
                raw = gen.text
                self.logger.debug(
                    "model_output",
                    project_id=packet.project_id,
                    task_id=packet.task_id,
                    agent_id=self.config.id,
                    content=raw[:1000],
                )
                if self.config.output_mode == "text":
                    if not raw.strip():
                        raise JSONExtractError("empty model output")
                    if self.config.role in (Role.worker, Role.librarian):
                        code, filename = parse_code_deliverable(raw)
                        packet.result = {"deliverable": code, "artifact_filename": filename, "notes": ""}
                    else:
                        field = _TEXT_FIELD_BY_ROLE.get(self.config.role, "deliverable")
                        packet.result = {field: raw.strip()}
                else:
                    data = extract_json(raw)
                    result: BaseModel | dict = schema(**data) if schema else data
                    packet.result = result.model_dump() if isinstance(result, BaseModel) else result
                packet.status = TaskStatus.done
                self.logger.info(
                    "agent_done",
                    project_id=packet.project_id,
                    task_id=packet.task_id,
                    agent_id=self.config.id,
                )
                if packet.task_id is not None:
                    self.db.save_packet(packet.task_id, "out", packet.model_dump())
                    self.db.update_task(packet.task_id, status="done")
                return packet

            except Exception as exc:  # noqa: BLE001 - classify and retry any failure
                last_exc = exc
                category = classify(exc)
                self.logger.warn(
                    "agent_attempt_failed",
                    project_id=packet.project_id,
                    task_id=packet.task_id,
                    agent_id=self.config.id,
                    content=summarize(category, exc, self.config.id) + f" (attempt {attempt})",
                )
                self.db.record_failure(
                    task_id=packet.task_id,
                    project_id=packet.project_id,
                    agent_id=self.config.id,
                    category=category,
                    detail=str(exc)[:500],
                    attempt=attempt,
                )
                if attempt < max_attempts:
                    time.sleep(self.config.retry.backoff_seconds * attempt)

        packet.status = TaskStatus.failed
        packet.errors.append(summarize(classify(last_exc), last_exc, self.config.id) if last_exc else "unknown")
        if packet.task_id is not None:
            self.db.save_packet(packet.task_id, "out", packet.model_dump())
            self.db.update_task(packet.task_id, status="failed")
        self.logger.error(
            "agent_failed",
            project_id=packet.project_id,
            task_id=packet.task_id,
            agent_id=self.config.id,
            content="; ".join(packet.errors),
        )
        return packet
