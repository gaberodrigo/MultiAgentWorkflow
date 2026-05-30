"""Pydantic models: agent configs, task packets, and per-role output schemas."""
from __future__ import annotations

from enum import Enum
from typing import Any

import json

from pydantic import BaseModel, Field, field_validator


class Role(str, Enum):
    coordinator = "coordinator"
    manager = "manager"
    worker = "worker"
    reviewer = "reviewer"
    monitor = "monitor"
    innovator = "innovator"
    mediator = "mediator"
    synthesis = "synthesis"
    librarian = "librarian"


class TaskType(str, Enum):
    delegate = "delegate"
    deliverable = "deliverable"
    review = "review"
    escalation = "escalation"
    diagnosis = "diagnosis"


class TaskStatus(str, Enum):
    pending = "pending"
    running = "running"
    done = "done"
    blocked = "blocked"
    failed = "failed"
    needs_revision = "needs_revision"


# --- agent configuration -------------------------------------------------

class ModelConfig(BaseModel):
    provider: str = "ollama"             # ollama | openai_compatible
    name: str = "llama3.1:8b"
    temperature: float = 0.3
    num_predict: int | None = None        # max tokens (ollama) / max_tokens (openai)
    fallback_provider: str | None = None  # e.g. "openai_compatible"
    fallback_name: str | None = None


class RetryConfig(BaseModel):
    max_attempts: int = 3
    backoff_seconds: float = 2.0


class EscalationConfig(BaseModel):
    after_attempts: int = 3
    to: str | None = None                 # agent id to escalate to


class AgentConfig(BaseModel):
    id: str
    name: str
    role: Role
    department: str | None = None
    reports_to: str | None = None
    model: ModelConfig = Field(default_factory=ModelConfig)
    tools: list[str] = Field(default_factory=list)
    memory_scope: str = "task"            # project | department | agent | task
    output_mode: str = "json"             # json | text (text = raw output, no JSON parse)
    retry: RetryConfig = Field(default_factory=RetryConfig)
    escalation: EscalationConfig = Field(default_factory=EscalationConfig)
    system_prompt: str = ""


class DepartmentConfig(BaseModel):
    name: str
    manager: str
    members: list[str] = Field(default_factory=list)
    reviewers: list[str] = Field(default_factory=list)


# --- the inter-agent message --------------------------------------------

class TaskPacket(BaseModel):
    task_id: int | None = None
    project_id: int
    parent_task_id: int | None = None
    from_agent: str
    to_agent: str
    type: TaskType = TaskType.delegate
    objective: str
    context: str = ""
    inputs: dict[str, Any] = Field(default_factory=dict)
    constraints: list[str] = Field(default_factory=list)
    status: TaskStatus = TaskStatus.pending
    result: Any = None
    errors: list[str] = Field(default_factory=list)
    attempts: int = 0


# --- per-role structured outputs (what the LLM is asked to emit) ---------

class DepartmentChoice(BaseModel):
    name: str
    why: str = ""


class CoordinatorOutput(BaseModel):
    brief: str
    departments: list[DepartmentChoice] = Field(default_factory=list)


class SubTask(BaseModel):
    to_agent: str
    objective: str
    inputs: dict[str, Any] = Field(default_factory=dict)


class ManagerOutput(BaseModel):
    summary: str = ""
    subtasks: list[SubTask] = Field(default_factory=list)


def _as_text(v) -> str:
    return v if isinstance(v, str) else json.dumps(v, default=str)


class WorkerOutput(BaseModel):
    deliverable: str
    notes: str = ""
    artifact_filename: str | None = None   # dev workers: name of code file to write

    @field_validator("deliverable", "notes", mode="before")
    @classmethod
    def _coerce_text(cls, v):
        return _as_text(v) if v is not None else ""


class ReviewIssue(BaseModel):
    severity: str = "low"                  # low | medium | high
    detail: str

    @field_validator("detail", mode="before")
    @classmethod
    def _coerce_detail(cls, v):
        return _as_text(v)


class ReviewerOutput(BaseModel):
    verdict: str = "pass"                  # pass | revise
    issues: list[ReviewIssue] = Field(default_factory=list)

    @field_validator("issues", mode="before")
    @classmethod
    def _coerce_issues(cls, v):
        # Small models sometimes emit issues as bare strings or a single value.
        if v is None:
            return []
        if isinstance(v, (str, dict)):
            v = [v]
        if not isinstance(v, list):
            return []
        return [{"detail": item} if isinstance(item, str) else item for item in v]


class MediatorOutput(BaseModel):
    category: str
    findings: str
    recommendation: str
    applied: bool = False


class SynthesisOutput(BaseModel):
    final_result: str

    @field_validator("final_result", mode="before")
    @classmethod
    def _coerce_final(cls, v):
        return _as_text(v) if v is not None else ""


ROLE_OUTPUT_SCHEMA: dict[Role, type[BaseModel]] = {
    Role.coordinator: CoordinatorOutput,
    Role.manager: ManagerOutput,
    Role.worker: WorkerOutput,
    Role.librarian: WorkerOutput,
    Role.reviewer: ReviewerOutput,
    Role.mediator: MediatorOutput,
    Role.synthesis: SynthesisOutput,
    Role.monitor: MediatorOutput,
    Role.innovator: MediatorOutput,
}
