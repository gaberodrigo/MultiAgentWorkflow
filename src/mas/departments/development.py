"""Development department: dev_lead -> workers (write code artifacts) -> Security/QA
reviewers gate -> System Monitor health summary."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

from ..models import TaskStatus
from .runner import run_generic_department

if TYPE_CHECKING:
    from ..orchestrator import Orchestrator


def run(orch: "Orchestrator", project_id: int, brief: str) -> dict:
    result = run_generic_department(orch, project_id, brief, "development", write_artifacts=True)

    # System Monitor reports on the health of the development run.
    health_context = _health_context(result)
    monitor_packet = orch.run_agent(
        "system_monitor",
        objective="Summarize the health of this development run and flag anything needing attention.",
        project_id=project_id,
        department="development",
        task_type="diagnosis",
        context=health_context,
    )
    if monitor_packet.status == TaskStatus.done:
        result["monitor"] = monitor_packet.result
        orch.db.record_diagnosis(
            failure_id=None, task_id=monitor_packet.task_id, project_id=project_id,
            category="monitor",
            findings=(monitor_packet.result or {}).get("findings", ""),
            recommendation=(monitor_packet.result or {}).get("recommendation", ""),
            applied=False,
        )
    return result


def _health_context(result: dict) -> str:
    rows = []
    for d in result.get("deliverables", []):
        verdicts = [r.get("verdict") for r in d.get("reviews", [])]
        rows.append({"worker": d["worker"], "status": d["status"], "review_verdicts": verdicts})
    return "Development subtask outcomes:\n" + json.dumps(rows, indent=2)
