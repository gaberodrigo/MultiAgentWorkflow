"""Load + validate agent/department YAML into typed configs and an org graph."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .models import AgentConfig, DepartmentConfig
from .settings import get_settings


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursive merge; override wins. Used to apply settings defaults under each agent."""
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


@dataclass
class Org:
    agents: dict[str, AgentConfig] = field(default_factory=dict)
    departments: dict[str, DepartmentConfig] = field(default_factory=dict)

    def get(self, agent_id: str) -> AgentConfig:
        if agent_id not in self.agents:
            raise KeyError(f"unknown agent id: {agent_id!r}")
        return self.agents[agent_id]

    def by_role(self, role: str) -> list[AgentConfig]:
        return [a for a in self.agents.values() if a.role.value == role]

    def first_by_role(self, role: str) -> AgentConfig | None:
        found = self.by_role(role)
        return found[0] if found else None

    def department_members(self, dept: str) -> list[AgentConfig]:
        return [a for a in self.agents.values() if a.department == dept]

    def children_of(self, agent_id: str) -> list[AgentConfig]:
        return [a for a in self.agents.values() if a.reports_to == agent_id]


def load_org(agents_dir: Path | None = None, config_dir: Path | None = None) -> Org:
    settings = get_settings()
    agents_dir = agents_dir or settings.agents_dir
    config_dir = config_dir or settings.config_dir
    defaults = settings.defaults or {}

    org = Org()

    for yaml_file in sorted(Path(agents_dir).glob("*.yaml")):
        raw = yaml.safe_load(yaml_file.read_text()) or {}
        merged = _deep_merge(defaults, raw)
        try:
            cfg = AgentConfig(**merged)
        except Exception as exc:  # noqa: BLE001 - surface which file failed
            raise ValueError(f"invalid agent config in {yaml_file.name}: {exc}") from exc
        if cfg.id in org.agents:
            raise ValueError(f"duplicate agent id {cfg.id!r} (in {yaml_file.name})")
        org.agents[cfg.id] = cfg

    dept_file = Path(config_dir) / "departments.yaml"
    if dept_file.exists():
        dept_raw = yaml.safe_load(dept_file.read_text()) or {}
        for name, body in (dept_raw.get("departments") or {}).items():
            org.departments[name] = DepartmentConfig(name=name, **body)

    _validate_references(org)
    return org


def _validate_references(org: Org) -> None:
    for agent in org.agents.values():
        if agent.reports_to and agent.reports_to not in org.agents:
            raise ValueError(f"{agent.id}: reports_to unknown agent {agent.reports_to!r}")
        if agent.escalation.to and agent.escalation.to not in org.agents:
            raise ValueError(f"{agent.id}: escalation.to unknown agent {agent.escalation.to!r}")
    for dept in org.departments.values():
        for ref in [dept.manager, *dept.members, *dept.reviewers]:
            if ref and ref not in org.agents:
                raise ValueError(f"department {dept.name!r}: unknown agent {ref!r}")
