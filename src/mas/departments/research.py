"""Research department: manager -> workers (+ Librarian RAG) -> Fact-Checker gate."""
from __future__ import annotations

from typing import TYPE_CHECKING

from .runner import run_generic_department

if TYPE_CHECKING:
    from ..orchestrator import Orchestrator


def run(orch: "Orchestrator", project_id: int, brief: str) -> dict:
    return run_generic_department(orch, project_id, brief, "research", write_artifacts=False)
