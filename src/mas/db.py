"""SQLite access layer. Thin helpers over a single connection."""
from __future__ import annotations

import json
import sqlite3
from importlib import resources
from pathlib import Path
from typing import Any, Iterable

from .settings import get_settings


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


class Database:
    """Owns the connection. Most callers use the module-level helpers below."""

    def __init__(self, db_path: str | Path | None = None):
        self.path = Path(db_path or get_settings().db_path)
        self.conn = _connect(self.path)

    def init_schema(self) -> None:
        schema = resources.files("mas").joinpath("schema.sql").read_text()
        self.conn.executescript(schema)
        self.conn.commit()

    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        cur = self.conn.execute(sql, tuple(params))
        self.conn.commit()
        return cur

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        return list(self.conn.execute(sql, tuple(params)).fetchall())

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, tuple(params)).fetchone()

    def insert(self, sql: str, params: Iterable[Any] = ()) -> int:
        cur = self.execute(sql, params)
        return int(cur.lastrowid)

    def close(self) -> None:
        self.conn.close()

    # -- domain helpers -------------------------------------------------

    def create_project(self, request: str) -> int:
        return self.insert("INSERT INTO projects(request) VALUES (?)", (request,))

    def set_project_brief(self, project_id: int, brief: dict, departments: list) -> None:
        self.execute(
            "UPDATE projects SET brief_json=?, departments_json=?, status='running', "
            "updated_at=datetime('now') WHERE id=?",
            (json.dumps(brief), json.dumps(departments), project_id),
        )

    def finish_project(self, project_id: int, final_result: str, status: str = "done") -> None:
        self.execute(
            "UPDATE projects SET final_result=?, status=?, updated_at=datetime('now') WHERE id=?",
            (final_result, status, project_id),
        )

    def create_task(
        self,
        project_id: int,
        agent_id: str,
        objective: str,
        task_type: str = "delegate",
        department: str | None = None,
        parent_task_id: int | None = None,
    ) -> int:
        return self.insert(
            "INSERT INTO tasks(project_id, parent_task_id, agent_id, department, type, objective) "
            "VALUES (?,?,?,?,?,?)",
            (project_id, parent_task_id, agent_id, department, task_type, objective),
        )

    def update_task(self, task_id: int, *, status: str | None = None, attempts: int | None = None) -> None:
        sets, params = [], []
        if status is not None:
            sets.append("status=?")
            params.append(status)
        if attempts is not None:
            sets.append("attempts=?")
            params.append(attempts)
        if not sets:
            return
        sets.append("updated_at=datetime('now')")
        params.append(task_id)
        self.execute(f"UPDATE tasks SET {', '.join(sets)} WHERE id=?", params)

    def save_packet(self, task_id: int, direction: str, payload: dict) -> int:
        return self.insert(
            "INSERT INTO task_packets(task_id, direction, payload_json) VALUES (?,?,?)",
            (task_id, direction, json.dumps(payload, default=str)),
        )

    def log(
        self,
        event: str,
        *,
        project_id: int | None = None,
        task_id: int | None = None,
        agent_id: str | None = None,
        level: str = "info",
        content: str | None = None,
    ) -> int:
        return self.insert(
            "INSERT INTO logs(project_id, task_id, agent_id, level, event, content) VALUES (?,?,?,?,?,?)",
            (project_id, task_id, agent_id, level, event, content),
        )

    def record_failure(
        self, *, task_id: int | None, project_id: int | None, agent_id: str | None,
        category: str, detail: str, attempt: int,
    ) -> int:
        return self.insert(
            "INSERT INTO failures(task_id, project_id, agent_id, category, detail, attempt) VALUES (?,?,?,?,?,?)",
            (task_id, project_id, agent_id, category, detail, attempt),
        )

    def record_diagnosis(
        self, *, failure_id: int | None, task_id: int | None, project_id: int | None,
        category: str, findings: str, recommendation: str, applied: bool,
    ) -> int:
        return self.insert(
            "INSERT INTO diagnoses(failure_id, task_id, project_id, category, findings, recommendation, applied) "
            "VALUES (?,?,?,?,?,?,?)",
            (failure_id, task_id, project_id, category, findings, recommendation, int(applied)),
        )
