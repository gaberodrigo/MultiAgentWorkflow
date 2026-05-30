"""Read-only web dashboard for the Multi-Agent Workflow.

Run via `mas serve` (which puts this directory on sys.path) or:
    uvicorn app:app --app-dir dashboard
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from mas.config_loader import load_org
from mas.db import Database

HERE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(HERE / "templates"))

app = FastAPI(title="Multi-Agent Workflow Dashboard")
app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")


def db() -> Database:
    return Database()


def _task_nodes(d: Database, project_id: int) -> list[dict]:
    rows = d.query(
        "SELECT id, parent_task_id, agent_id, department, type, status, attempts "
        "FROM tasks WHERE project_id = ? ORDER BY id",
        (project_id,),
    )
    depth: dict[int, int] = {}
    nodes = []
    for r in rows:
        dpt = 0 if not r["parent_task_id"] else depth.get(r["parent_task_id"], 0) + 1
        depth[r["id"]] = dpt
        nodes.append({
            "id": r["id"], "depth": dpt, "agent": r["agent_id"], "department": r["department"],
            "type": r["type"], "status": r["status"], "attempts": r["attempts"],
        })
    return nodes


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    d = db()
    projects = d.query("SELECT id, status, request, created_at FROM projects ORDER BY id DESC LIMIT 50")
    org = load_org()
    d.close()
    return templates.TemplateResponse(
        request,
        "index.html",
        {"projects": projects, "agent_count": len(org.agents),
         "dept_count": len(org.departments)},
    )


@app.get("/org", response_class=HTMLResponse)
def org_view(request: Request):
    org = load_org()
    depts = []
    for name, dept in org.departments.items():
        depts.append({
            "name": name,
            "manager": org.agents.get(dept.manager),
            "members": [org.agents[m] for m in dept.members if m in org.agents],
            "reviewers": [org.agents[r] for r in dept.reviewers if r in org.agents],
        })
    specials = [org.agents[s] for s in ("coordinator", "mediator_hr", "synthesis") if s in org.agents]
    return templates.TemplateResponse(
        request, "org.html", {"departments": depts, "specials": specials}
    )


@app.get("/project/{project_id}", response_class=HTMLResponse)
def project_view(request: Request, project_id: int):
    d = db()
    p = d.query_one("SELECT * FROM projects WHERE id = ?", (project_id,))
    if not p:
        d.close()
        return HTMLResponse(f"<h1>No project {project_id}</h1>", status_code=404)
    brief = json.loads(p["brief_json"]) if p["brief_json"] else {}
    departments = json.loads(p["departments_json"]) if p["departments_json"] else []
    nodes = _task_nodes(d, project_id)
    failures = d.query(
        "SELECT agent_id, category, detail, attempt FROM failures WHERE project_id = ? ORDER BY id", (project_id,)
    )
    diagnoses = d.query(
        "SELECT category, findings, recommendation, applied FROM diagnoses WHERE project_id = ? ORDER BY id",
        (project_id,),
    )
    d.close()
    return templates.TemplateResponse(
        request,
        "project.html",
        {
            "p": p, "project_id": project_id,
            "brief": brief.get("brief") if isinstance(brief, dict) else str(brief),
            "departments": departments, "nodes": nodes,
            "failures": failures, "diagnoses": diagnoses,
        },
    )


@app.get("/api/project/{project_id}/state")
def project_state(project_id: int):
    d = db()
    p = d.query_one("SELECT status FROM projects WHERE id = ?", (project_id,))
    nodes = _task_nodes(d, project_id)
    logs = d.query(
        "SELECT created_at, level, agent_id, event, content FROM logs WHERE project_id = ? ORDER BY id DESC LIMIT 60",
        (project_id,),
    )
    d.close()
    return JSONResponse({
        "status": p["status"] if p else "unknown",
        "tasks": nodes,
        "logs": [dict(r) for r in reversed(logs)],
    })


@app.get("/healthz")
def healthz():
    return {"ok": True}
