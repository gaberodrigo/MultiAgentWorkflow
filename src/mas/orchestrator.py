"""Top-level routing: Coordinator -> departments -> Mediator/Innovator -> Synthesis."""
from __future__ import annotations

import json

from .agent import Agent
from .config_loader import Org, load_org
from .db import Database
from .departments import development, research, security_qa
from .logging_util import EventLogger
from .models import TaskPacket, TaskStatus, TaskType
from .providers.registry import ProviderRegistry
from .settings import Settings, get_settings

_VALID_DEPARTMENTS = ("research", "development", "security_qa")


class Orchestrator:
    def __init__(
        self,
        org: Org | None = None,
        db: Database | None = None,
        registry: ProviderRegistry | None = None,
        logger: EventLogger | None = None,
        settings: Settings | None = None,
    ):
        self.settings = settings or get_settings()
        self.org = org or load_org()
        self.db = db or Database()
        self.registry = registry or ProviderRegistry(self.settings)
        self.logger = logger or EventLogger(self.db, level=self.settings.log_level)

    # -- single-agent execution ----------------------------------------

    def run_agent(
        self,
        agent_id: str,
        *,
        objective: str,
        project_id: int,
        department: str | None = None,
        task_type: str = "delegate",
        parent_task_id: int | None = None,
        context: str = "",
        inputs: dict | None = None,
        constraints: list[str] | None = None,
    ) -> TaskPacket:
        cfg = self.org.get(agent_id)
        task_id = self.db.create_task(
            project_id, agent_id, objective, task_type,
            department or cfg.department, parent_task_id,
        )
        packet = TaskPacket(
            task_id=task_id,
            project_id=project_id,
            parent_task_id=parent_task_id,
            from_agent="orchestrator",
            to_agent=agent_id,
            type=TaskType(task_type),
            objective=objective,
            context=context,
            inputs=inputs or {},
            constraints=constraints or [],
        )
        agent = Agent(cfg, self.registry, self.db, self.logger, self.settings)
        result = agent.run(packet)

        if result.status == TaskStatus.failed and agent_id != "mediator_hr":
            self._escalate(result, project_id)
        return result

    # -- failure escalation -> Mediator/HR -----------------------------

    def _escalate(self, failed_packet: TaskPacket, project_id: int) -> None:
        cfg = self.org.get(failed_packet.to_agent)
        if not cfg.escalation.to or cfg.escalation.to not in self.org.agents:
            return
        failures = self.db.query(
            "SELECT id, category, detail, attempt FROM failures "
            "WHERE task_id = ? ORDER BY id DESC LIMIT 5",
            (failed_packet.task_id,),
        )
        latest_failure_id = failures[0]["id"] if failures else None
        failure_summary = "\n".join(
            f"- attempt {f['attempt']} [{f['category']}]: {f['detail']}" for f in failures
        )
        self.logger.warn(
            "escalation", project_id=project_id, task_id=failed_packet.task_id,
            agent_id=failed_packet.to_agent, content=f"escalating to {cfg.escalation.to}",
        )
        med = self.run_agent(
            cfg.escalation.to,
            objective=f"Diagnose repeated failures of agent '{failed_packet.to_agent}'.",
            project_id=project_id,
            task_type="diagnosis",
            parent_task_id=failed_packet.task_id,
            context=(
                f"Failing agent: {failed_packet.to_agent} (role={cfg.role.value}, "
                f"model={cfg.model.provider}:{cfg.model.name}, tools={cfg.tools})\n"
                f"Task objective: {failed_packet.objective}\n\n"
                f"Recent failures:\n{failure_summary}"
            ),
        )
        if med.status == TaskStatus.done and isinstance(med.result, dict):
            self.db.record_diagnosis(
                failure_id=latest_failure_id,
                task_id=failed_packet.task_id,
                project_id=project_id,
                category=med.result.get("category", "unknown"),
                findings=med.result.get("findings", ""),
                recommendation=med.result.get("recommendation", ""),
                applied=bool(med.result.get("applied", False)),
            )

    # -- innovator (cross-failure improvement) -------------------------

    def _run_innovator(self, project_id: int, brief: str) -> dict | None:
        failures = self.db.query(
            "SELECT agent_id, category, detail FROM failures WHERE project_id = ? ORDER BY id DESC LIMIT 12",
            (project_id,),
        )
        if not failures:
            return None
        context = "Brief:\n" + brief + "\n\nFailures observed this run:\n" + "\n".join(
            f"- {f['agent_id']} [{f['category']}]: {f['detail'][:120]}" for f in failures
        )
        packet = self.run_agent(
            "innovator",
            objective="Propose the highest-leverage process improvement based on these failures.",
            project_id=project_id,
            department="development",
            task_type="diagnosis",
            context=context,
        )
        if packet.status == TaskStatus.done and isinstance(packet.result, dict):
            self.db.record_diagnosis(
                failure_id=None, task_id=packet.task_id, project_id=project_id,
                category=packet.result.get("category", "improvement"),
                findings=packet.result.get("findings", ""),
                recommendation=packet.result.get("recommendation", ""),
                applied=False,
            )
            return packet.result
        return None

    # -- full project ---------------------------------------------------

    def run_project(self, request: str) -> dict:
        project_id = self.db.create_project(request)
        self.logger.info("project_start", project_id=project_id, content=request)

        coord = self.run_agent(
            "coordinator", objective=request, project_id=project_id, task_type="delegate"
        )
        if coord.status == TaskStatus.done and isinstance(coord.result, dict):
            brief = coord.result.get("brief", request)
            chosen = [
                d.get("name") for d in coord.result.get("departments", [])
                if d.get("name") in _VALID_DEPARTMENTS
            ]
        else:
            brief, chosen = request, []

        if not chosen:  # graceful degradation if the coordinator misbehaved
            chosen = ["research"]
            self.logger.warn("coordinator_fallback", project_id=project_id, content="defaulting to research")

        self.db.set_project_brief(project_id, coord.result if isinstance(coord.result, dict) else {"brief": brief}, chosen)
        self.logger.info("departments_selected", project_id=project_id, content=", ".join(chosen))

        order = {"research": 0, "development": 1, "security_qa": 2}
        chosen = sorted(set(chosen), key=lambda d: order.get(d, 9))

        dept_results: dict = {}
        for dept in chosen:
            self.logger.info("department_start", project_id=project_id, content=dept)
            if dept == "research":
                dept_results["research"] = research.run(self, project_id, brief)
            elif dept == "development":
                dept_results["development"] = development.run(self, project_id, brief)
            elif dept == "security_qa":
                # Development already runs these reviewers inline as its gate; avoid
                # double-reviewing. Run a standalone pass only when there was no dev work.
                if "development" in dept_results:
                    dept_results["security_qa"] = {
                        "department": "security_qa",
                        "note": "Review performed inline as the Development gate (same reviewers).",
                        "reviews": [],
                    }
                    self.logger.info("security_qa_folded", project_id=project_id,
                                     content="reviewed inline during development")
                else:
                    dept_results["security_qa"] = security_qa.run(self, project_id, brief, dept_results)

        innovation = self._run_innovator(project_id, brief)

        final = self._synthesize(project_id, brief, dept_results, innovation)
        self.db.finish_project(project_id, final)
        self.logger.info("project_done", project_id=project_id)

        return {
            "project_id": project_id,
            "brief": brief,
            "departments": chosen,
            "dept_results": dept_results,
            "final_result": final,
        }

    def _synthesize(self, project_id: int, brief: str, dept_results: dict, innovation: dict | None) -> str:
        context_parts = [f"Project brief:\n{brief}"]
        for name, res in dept_results.items():
            context_parts.append(f"## {name} department output\n{json.dumps(res, indent=2, default=str)[:4000]}")
        if innovation:
            context_parts.append(f"## Process note (Innovator)\n{json.dumps(innovation, default=str)}")

        packet = self.run_agent(
            "synthesis",
            objective="Combine all department outputs into one clean final result for the user.",
            project_id=project_id,
            task_type="deliverable",
            context="\n\n".join(context_parts),
        )
        if packet.status == TaskStatus.done and isinstance(packet.result, dict):
            return packet.result.get("final_result", "")
        # Fallback: stitch deliverables directly if synthesis failed.
        return _fallback_summary(brief, dept_results)


def _fallback_summary(brief: str, dept_results: dict) -> str:
    lines = [f"# Result (synthesis unavailable)\n\n**Brief:** {brief}\n"]
    for name, res in dept_results.items():
        lines.append(f"## {name}")
        for d in res.get("deliverables", []):
            lines.append(f"- **{d['worker']}**: {d['deliverable'][:500]}")
    return "\n".join(lines)
