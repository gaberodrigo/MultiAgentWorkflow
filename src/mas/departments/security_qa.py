"""Security / QA department: review-only. Runs its reviewers over the work produced by
other departments (typically Development), or over the brief if nothing was built."""
from __future__ import annotations

from typing import TYPE_CHECKING

from ..models import Role, TaskStatus

if TYPE_CHECKING:
    from ..orchestrator import Orchestrator


def run(orch: "Orchestrator", project_id: int, brief: str, prior_results: dict) -> dict:
    dept = orch.org.departments["security_qa"]
    reviewer_ids = [m for m in dept.members if orch.org.get(m).role == Role.reviewer]

    target, target_label = _build_target(prior_results, brief)

    reviews: list[dict] = []
    for reviewer_id in reviewer_ids:
        rpacket = orch.run_agent(
            reviewer_id,
            objective=f"Perform a security/QA review of: {target_label}.",
            project_id=project_id,
            department="security_qa",
            task_type="review",
            context=f"Project brief:\n{brief}",
            inputs={"deliverable": target},
        )
        rres = rpacket.result or {}
        reviews.append({
            "reviewer": reviewer_id,
            "verdict": rres.get("verdict", "pass") if rpacket.status == TaskStatus.done else "error",
            "issues": rres.get("issues", []),
        })

    return {"department": "security_qa", "target": target_label, "reviews": reviews}


def _build_target(prior_results: dict, brief: str) -> tuple[str, str]:
    dev = prior_results.get("development")
    if dev and dev.get("deliverables"):
        chunks = []
        for d in dev["deliverables"]:
            chunks.append(f"### {d['worker']} ({d.get('artifact') or 'inline'})\n{d['deliverable']}")
        return "\n\n".join(chunks), "development deliverables"
    return brief, "project brief (no code was produced)"
