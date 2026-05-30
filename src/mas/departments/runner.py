"""Generic department runner: manager decomposes -> workers deliver -> reviewers gate.

Department modules (research/development/security_qa) are thin wrappers over this so the
behavior stays config-driven and a new department needs no new control flow.
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

from ..config_loader import DepartmentConfig
from ..models import Role, TaskStatus
from ..tools.base import ToolContext
from ..tools.file_io import write_artifact

if TYPE_CHECKING:
    from ..orchestrator import Orchestrator


def deliverable_text(result) -> str:
    if isinstance(result, dict):
        return result.get("deliverable") or result.get("summary") or json.dumps(result, default=str)
    return str(result) if result is not None else ""


def _worker_member_ids(orch: "Orchestrator", dept: DepartmentConfig) -> list[str]:
    ids = []
    for mid in dept.members:
        role = orch.org.get(mid).role
        if role in (Role.worker, Role.librarian):
            ids.append(mid)
    return ids


def _format_issues(reviews: list[dict]) -> str:
    lines = []
    for rv in reviews:
        for issue in rv.get("issues", []):
            lines.append(f"- [{issue.get('severity', 'low')}] ({rv['reviewer']}) {issue.get('detail', '')}")
    return "\n".join(lines) if lines else "- (no specific issues captured)"


def _maybe_write_artifact(orch: "Orchestrator", project_id: int, agent_id: str, result: dict) -> str | None:
    fname = (result or {}).get("artifact_filename")
    content = (result or {}).get("deliverable")
    if not fname or not content:
        return None
    ctx = ToolContext(
        db=orch.db, registry=orch.registry, settings=orch.settings,
        project_id=project_id, agent_id=agent_id,
    )
    path = write_artifact(ctx, fname, content)
    rel = path.relative_to(orch.settings.root) if orch.settings.root in path.parents else path
    orch.logger.info("artifact_written", project_id=project_id, agent_id=agent_id, content=str(rel))
    return str(rel)


def _review_and_revise(
    orch: "Orchestrator", dept: DepartmentConfig, project_id: int, brief: str,
    worker_id: str, worker_packet, parent_task_id: int | None, write_artifacts: bool,
) -> dict:
    """Run reviewers over a deliverable; on 'revise', send issues back to the worker."""
    max_loops = int(orch.settings.limits.get("max_review_loops", 2))
    current = worker_packet
    all_reviews: list[dict] = []

    for loop in range(max_loops):
        deliverable = deliverable_text(current.result)
        loop_reviews: list[dict] = []
        needs_revision = False

        for reviewer_id in dept.reviewers:
            rpacket = orch.run_agent(
                reviewer_id,
                objective=f"Review the deliverable produced by {worker_id}.",
                project_id=project_id,
                department=dept.name,
                task_type="review",
                parent_task_id=parent_task_id,
                context=f"Project brief:\n{brief}",
                inputs={"deliverable": deliverable},
            )
            rres = rpacket.result or {}
            verdict = rres.get("verdict", "pass") if rpacket.status == TaskStatus.done else "error"
            review_row = {"reviewer": reviewer_id, "verdict": verdict, "issues": rres.get("issues", [])}
            loop_reviews.append(review_row)
            if verdict == "revise":
                needs_revision = True

        all_reviews.extend(loop_reviews)
        if not needs_revision or loop == max_loops - 1:
            break

        issues_text = _format_issues(loop_reviews)
        orch.logger.info(
            "revision_requested", project_id=project_id, agent_id=worker_id,
            content=f"loop {loop + 1}: {issues_text[:200]}",
        )
        current = orch.run_agent(
            worker_id,
            objective=worker_packet.objective,
            project_id=project_id,
            department=dept.name,
            parent_task_id=parent_task_id,
            context=f"Revise your previous deliverable to address these review issues:\n{issues_text}",
            inputs={"previous_deliverable": deliverable},
            constraints=["Address every listed issue.", "Return the complete revised deliverable."],
        )
        if write_artifacts and current.status == TaskStatus.done:
            _maybe_write_artifact(orch, project_id, worker_id, current.result)

    return {
        "worker": worker_id,
        "status": current.status.value,
        "deliverable": deliverable_text(current.result),
        "artifact": (current.result or {}).get("artifact_filename") if isinstance(current.result, dict) else None,
        "reviews": all_reviews,
    }


def run_generic_department(
    orch: "Orchestrator", project_id: int, brief: str, dept_name: str,
    *, write_artifacts: bool = False,
) -> dict:
    dept = orch.org.departments[dept_name]
    worker_ids = _worker_member_ids(orch, dept)

    manager_packet = orch.run_agent(
        dept.manager,
        objective=f"Plan and delegate the {dept_name} work for this project.",
        project_id=project_id,
        department=dept_name,
        context=f"Project brief:\n{brief}\n\nAvailable worker ids you may delegate to: {worker_ids}",
    )

    subtasks: list[dict] = []
    if manager_packet.status == TaskStatus.done and isinstance(manager_packet.result, dict):
        subtasks = manager_packet.result.get("subtasks", []) or []

    # Keep only subtasks addressed to real workers; fall back if the manager produced none.
    valid = [st for st in subtasks if st.get("to_agent") in worker_ids]
    if not valid:
        fallback_worker = worker_ids[0] if worker_ids else None
        orch.logger.warn(
            "manager_no_valid_subtasks", project_id=project_id, agent_id=dept.manager,
            content=f"falling back to {fallback_worker}",
        )
        if fallback_worker:
            valid = [{"to_agent": fallback_worker, "objective": brief, "inputs": {}}]

    results: list[dict] = []
    mgr_task_id = manager_packet.task_id
    for st in valid:
        worker_id = st["to_agent"]
        worker_packet = orch.run_agent(
            worker_id,
            objective=st.get("objective", brief),
            project_id=project_id,
            department=dept_name,
            parent_task_id=mgr_task_id,
            context=f"Project brief:\n{brief}",
            inputs=st.get("inputs", {}) or {},
        )
        if write_artifacts and worker_packet.status == TaskStatus.done:
            _maybe_write_artifact(orch, project_id, worker_id, worker_packet.result)

        reviewed = _review_and_revise(
            orch, dept, project_id, brief, worker_id, worker_packet, mgr_task_id, write_artifacts
        )
        results.append(reviewed)

    return {
        "department": dept_name,
        "manager": dept.manager,
        "manager_summary": (manager_packet.result or {}).get("summary", "") if isinstance(manager_packet.result, dict) else "",
        "manager_status": manager_packet.status.value,
        "deliverables": results,
    }
