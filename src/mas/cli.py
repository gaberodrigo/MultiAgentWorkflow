"""`mas` command-line interface."""
from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.tree import Tree

from .settings import get_settings

app = typer.Typer(help="Multi-Agent Workflow — an org chart for AI agents.", no_args_is_help=True)
agents_app = typer.Typer(help="Inspect the agent org chart.")
project_app = typer.Typer(help="Inspect projects.")
docs_app = typer.Typer(help="Manage the Librarian's local document corpus.")
db_app = typer.Typer(help="Database maintenance.")
app.add_typer(agents_app, name="agents")
app.add_typer(project_app, name="project")
app.add_typer(docs_app, name="docs")
app.add_typer(db_app, name="db")

console = Console()


def _db():
    from .db import Database
    return Database()


def _registry():
    from .providers.registry import ProviderRegistry
    return ProviderRegistry()


# -- init -----------------------------------------------------------------

@app.command()
def init(seed: bool = typer.Option(True, help="Seed the Librarian with data/sample_docs.")):
    """Create the database, validate all agent configs, and seed sample docs."""
    from .config_loader import load_org

    settings = get_settings()
    db = _db()
    db.init_schema()
    console.print(f"[green]DB ready[/] at {settings.db_path}")

    org = load_org()
    console.print(f"[green]Validated[/] {len(org.agents)} agents across {len(org.departments)} departments")

    if seed:
        from .docs import seed_sample_docs

        sample_dir = settings.root / "data" / "sample_docs"
        try:
            n = seed_sample_docs(db, _registry(), sample_dir)
            console.print(f"[green]Seeded[/] {n} documents into the Librarian corpus")
        except Exception as exc:  # noqa: BLE001
            console.print(f"[yellow]Skipped doc seeding[/] (is Ollama running?): {exc}")
    db.close()


# -- run ------------------------------------------------------------------

@app.command()
def run(request: str = typer.Argument(..., help="The project request, in quotes.")):
    """Run a full multi-agent project end-to-end."""
    from .orchestrator import Orchestrator

    orch = Orchestrator()
    console.rule("[bold]Multi-Agent Workflow")
    result = orch.run_project(request)
    console.rule("[bold green]Final Result")
    console.print(Panel.fit(result["final_result"] or "(empty)", title=f"project {result['project_id']}"))
    console.print(
        f"\nDepartments: {', '.join(result['departments'])}  |  "
        f"Inspect: [cyan]mas project show {result['project_id']}[/]"
    )
    orch.db.close()


# -- status / project -----------------------------------------------------

def _task_tree(db, project_id: int) -> Tree:
    rows = db.query(
        "SELECT id, parent_task_id, agent_id, department, type, status, attempts "
        "FROM tasks WHERE project_id = ? ORDER BY id",
        (project_id,),
    )
    tree = Tree(f"[bold]project {project_id}")
    nodes: dict[int, Tree] = {}
    color = {"done": "green", "failed": "red", "running": "yellow", "needs_revision": "magenta"}
    for r in rows:
        label = (
            f"[{color.get(r['status'], 'white')}]{r['status']}[/] "
            f"{r['agent_id']} ([dim]{r['type']}/{r['department'] or '-'}[/], attempts={r['attempts']})"
        )
        parent = nodes.get(r["parent_task_id"]) if r["parent_task_id"] else tree
        nodes[r["id"]] = (parent or tree).add(label)
    return tree


@app.command()
def status(project_id: int = typer.Argument(None, help="Project id (omit for a list).")):
    """Show project status and the task tree."""
    db = _db()
    if project_id is None:
        rows = db.query("SELECT id, status, request FROM projects ORDER BY id DESC LIMIT 20")
        table = Table("id", "status", "request")
        for r in rows:
            table.add_row(str(r["id"]), r["status"], (r["request"] or "")[:70])
        console.print(table)
    else:
        p = db.query_one("SELECT * FROM projects WHERE id = ?", (project_id,))
        if not p:
            console.print(f"[red]no project {project_id}[/]")
            raise typer.Exit(1)
        console.print(f"[bold]Project {project_id}[/] — status: {p['status']}")
        console.print(_task_tree(db, project_id))
    db.close()


@project_app.command("show")
def project_show(project_id: int):
    """Show the brief, deliverables, and final result for a project."""
    import json

    db = _db()
    p = db.query_one("SELECT * FROM projects WHERE id = ?", (project_id,))
    if not p:
        console.print(f"[red]no project {project_id}[/]")
        raise typer.Exit(1)
    brief = json.loads(p["brief_json"]) if p["brief_json"] else {}
    console.print(Panel.fit((brief.get("brief") if isinstance(brief, dict) else str(brief)) or p["request"], title="Brief"))
    if p["departments_json"]:
        console.print(f"Departments: {', '.join(json.loads(p['departments_json']))}")
    console.print(_task_tree(db, project_id))
    if p["final_result"]:
        console.print(Panel.fit(p["final_result"], title="Final Result"))
    db.close()


# -- agents ---------------------------------------------------------------

@agents_app.command("list")
def agents_list():
    """List the org chart (Coordinator -> departments -> members)."""
    from .config_loader import load_org

    org = load_org()
    tree = Tree("[bold]Coordinator")
    coord = tree.add("[cyan]coordinator[/] (Main Coordinator)")
    for dept_name, dept in org.departments.items():
        dnode = coord.add(f"[bold]{dept_name}[/] — manager: {dept.manager}")
        for mid in dept.members:
            a = org.agents.get(mid)
            if a:
                dnode.add(f"{a.id} [dim]({a.role.value}, {a.model.provider}:{a.model.name})[/]")
        for rid in dept.reviewers:
            dnode.add(f"[yellow]{rid}[/] [dim](reviewer)[/]")
    for special in ("mediator_hr", "synthesis"):
        a = org.agents.get(special)
        if a:
            tree.add(f"[magenta]{a.id}[/] [dim]({a.role.value})[/]")
    console.print(tree)


@agents_app.command("show")
def agents_show(agent_id: str):
    """Show one agent's full config."""
    from .config_loader import load_org

    org = load_org()
    if agent_id not in org.agents:
        console.print(f"[red]unknown agent {agent_id}[/]")
        raise typer.Exit(1)
    a = org.agents[agent_id]
    console.print(Panel.fit(a.system_prompt or "(no prompt)", title=f"{a.id} — {a.name}"))
    table = Table(show_header=False)
    table.add_row("role", a.role.value)
    table.add_row("department", a.department or "-")
    table.add_row("reports_to", a.reports_to or "-")
    table.add_row("model", f"{a.model.provider}:{a.model.name} (temp={a.model.temperature})")
    table.add_row("tools", ", ".join(a.tools) or "-")
    table.add_row("memory_scope", a.memory_scope)
    table.add_row("retry", f"max_attempts={a.retry.max_attempts}, backoff={a.retry.backoff_seconds}s")
    table.add_row("escalation", f"after {a.escalation.after_attempts} -> {a.escalation.to or '-'}")
    console.print(table)


# -- logs / failures ------------------------------------------------------

@app.command()
def logs(
    project_id: int,
    agent: str = typer.Option(None, "--agent", help="Filter by agent id."),
    level: str = typer.Option(None, "--level", help="Minimum level: debug/info/warn/error."),
    limit: int = typer.Option(80, help="Max rows."),
):
    """Show structured logs for a project."""
    db = _db()
    sql = "SELECT created_at, level, agent_id, event, content FROM logs WHERE project_id = ?"
    params: list = [project_id]
    if agent:
        sql += " AND agent_id = ?"
        params.append(agent)
    if level:
        order = {"debug": 10, "info": 20, "warn": 30, "error": 40}
        sql += " AND CASE level WHEN 'debug' THEN 10 WHEN 'info' THEN 20 WHEN 'warn' THEN 30 WHEN 'error' THEN 40 ELSE 20 END >= ?"
        params.append(order.get(level, 20))
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    table = Table("time", "level", "agent", "event", "content")
    for r in reversed(db.query(sql, params)):
        table.add_row(r["created_at"][11:], r["level"], r["agent_id"] or "-", r["event"], (r["content"] or "")[:60])
    console.print(table)
    db.close()


@app.command()
def failures(project_id: int):
    """Show failures and Mediator/HR diagnoses for a project."""
    db = _db()
    frows = db.query(
        "SELECT agent_id, category, detail, attempt FROM failures WHERE project_id = ? ORDER BY id",
        (project_id,),
    )
    ftable = Table("agent", "category", "attempt", "detail", title="Failures")
    for r in frows:
        ftable.add_row(r["agent_id"] or "-", r["category"], str(r["attempt"]), (r["detail"] or "")[:70])
    console.print(ftable)

    drows = db.query(
        "SELECT category, findings, recommendation, applied FROM diagnoses WHERE project_id = ? ORDER BY id",
        (project_id,),
    )
    dtable = Table("category", "findings", "recommendation", "applied", title="Diagnoses (Mediator/Monitor/Innovator)")
    for r in drows:
        dtable.add_row(r["category"] or "-", (r["findings"] or "")[:50], (r["recommendation"] or "")[:50], "yes" if r["applied"] else "no")
    console.print(dtable)
    db.close()


# -- docs -----------------------------------------------------------------

@docs_app.command("add")
def docs_add(path: str):
    """Add a document to the Librarian corpus (embeds on add)."""
    from .docs import ingest_path

    p = Path(path)
    if not p.exists():
        console.print(f"[red]no such file: {path}[/]")
        raise typer.Exit(1)
    db = _db()
    doc_id = ingest_path(db, _registry(), p)
    console.print(f"[green]Added[/] document {doc_id}: {p.name}")
    db.close()


@docs_app.command("list")
def docs_list():
    """List documents in the Librarian corpus."""
    db = _db()
    rows = db.query(
        "SELECT d.id, d.title, d.source, COUNT(c.id) chunks "
        "FROM documents d LEFT JOIN doc_chunks c ON c.document_id = d.id GROUP BY d.id ORDER BY d.id"
    )
    table = Table("id", "title", "source", "chunks")
    for r in rows:
        table.add_row(str(r["id"]), r["title"], r["source"] or "-", str(r["chunks"]))
    console.print(table)
    db.close()


# -- serve ----------------------------------------------------------------

@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000):
    """Launch the read-only web dashboard."""
    import sys

    import uvicorn

    root = get_settings().root
    sys.path.insert(0, str(root / "dashboard"))
    from app import app as dashboard_app  # type: ignore

    console.print(f"[green]Dashboard[/] at http://{host}:{port}")
    uvicorn.run(dashboard_app, host=host, port=port)


# -- db -------------------------------------------------------------------

@db_app.command("reset")
def db_reset(yes: bool = typer.Option(False, "--yes", help="Confirm wipe.")):
    """Delete and recreate the database (destructive)."""
    settings = get_settings()
    if not yes:
        console.print("[yellow]This wipes all projects/logs.[/] Re-run with --yes to confirm.")
        raise typer.Exit(1)
    if settings.db_path.exists():
        settings.db_path.unlink()
    db = _db()
    db.init_schema()
    console.print(f"[green]Reset[/] {settings.db_path}")
    db.close()


if __name__ == "__main__":
    app()
