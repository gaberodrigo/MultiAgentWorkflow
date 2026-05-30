# Multi-Agent Workflow — an org chart for AI agents

A project-based multi-agent orchestration system modeled on a company org chart. A **Main
Coordinator** receives a request, writes a brief, and routes work to **department
managers**. Managers delegate to narrowly-scoped **workers**. **Reviewers** gate quality.
A **Synthesis** agent produces the final result. A cross-cutting **Mediator/HR** agent
diagnoses repeated failures.

Every agent has its own system prompt, model, tools, and memory scope — defined entirely
in YAML. **Adding an agent never requires touching core code.**

```
                          Main Coordinator
                                 |
        ┌────────────────────────┼────────────────────────┐
        ▼                        ▼                         ▼
  Research Dept            Development Dept          Security / QA Dept
  ─ Research Manager       ─ Dev Lead                ─ Security Reviewer
  ─ Research Worker 1-3    ─ Frontend Worker         ─ Code Quality Reviewer
  ─ Fact-Checker (skeptic) ─ Backend Worker          ─ Prompt Safety Reviewer
  ─ Librarian (local RAG)  ─ Debugging Worker
                           ─ System Monitor
                           ─ Innovator

  Cross-cutting:  Mediator / HR   Terminal:  Synthesis Agent
```

## Why it's not one giant agent

- The **Coordinator** only writes a brief and picks departments — it never does the work.
- **Managers** only summarize and delegate — they never write deliverables.
- **Workers** return exactly one deliverable — they never plan or critique.
- **Reviewers** only flag issues — they never rewrite.
- Agents talk to each other through **structured task packets**, persisted in SQLite.

## Requirements

- Python 3.11+
- [Ollama](https://ollama.com) running locally with two models pulled:
  ```bash
  ollama pull llama3.1:8b        # drives every agent
  ollama pull nomic-embed-text   # embeddings for the Librarian
  ```
- (Optional) An OpenAI-compatible endpoint (OpenRouter, Groq, OpenAI, …) as a fallback.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
cp .env.example .env          # optional; sensible defaults work out of the box
mas init                      # create the DB, validate configs, seed the Librarian
```

## Quick start

```bash
# Research-style request (Coordinator -> Research -> Synthesis)
mas run "Compare SQLite vs Postgres for a small single-user app"

# Build-style request (Coordinator -> Development + Security/QA -> Synthesis)
mas run "Build a small Python CLI todo app"

mas status                    # list projects
mas project show 1            # brief, task tree, deliverables, final result
mas serve                     # open the dashboard at http://127.0.0.1:8000
```

Generated code lands in `artifacts/project_<id>/`.

## CLI reference

| Command | Description |
|---|---|
| `mas init` | Create the DB, validate all agent configs, seed `data/sample_docs`. |
| `mas run "<request>"` | Run a full multi-agent project end-to-end. |
| `mas status [id]` | List projects, or show one project's task tree. |
| `mas project show <id>` | Brief, task tree, deliverables, and final result. |
| `mas agents list` | Print the org chart. |
| `mas agents show <id>` | Show one agent's full config and prompt. |
| `mas logs <id> [--agent A] [--level L]` | Structured logs for a project. |
| `mas failures <id>` | Failures and Mediator/Monitor/Innovator diagnoses. |
| `mas docs add <path>` / `mas docs list` | Manage the Librarian corpus (embeds on add). |
| `mas serve [--port 8000]` | Launch the read-only web dashboard. |
| `mas db reset --yes` | Wipe and recreate the database. |

## How a run flows

1. **Coordinator** interprets the request, writes a brief, and selects departments.
2. Each department's **manager** decomposes the work into narrow subtasks.
3. **Workers** execute subtasks. Research workers consult the **Librarian** (embedding
   search over the local corpus); Development workers write code to `artifacts/`.
4. **Reviewers** critique each deliverable. A `revise` verdict routes it back to the
   worker (bounded by `max_review_loops`).
5. The **System Monitor** summarizes development health; the **Innovator** proposes
   improvements when failures recur.
6. **Synthesis** combines everything into one clean final result.

Failures retry with backoff, are classified (`prompt_error`, `missing_tool`,
`model_error`, `api_error`, `unclear_scope`, `output_parse_error`), and escalate to
**Mediator/HR**, which records a root-cause diagnosis and recommendation.

## Configuration

- `config/settings.yaml` — global defaults inherited by every agent (model, retry,
  escalation target, memory scope) plus orchestration limits.
- `config/departments.yaml` — the org chart as data (manager, members, reviewers).
- `config/agents/*.yaml` — one file per agent.

### Agent config format

```yaml
id: research_worker_1
name: "Research Worker — Overview & Definitions"
role: worker                 # coordinator|manager|worker|reviewer|monitor|innovator|mediator|synthesis|librarian
department: research
reports_to: research_manager
model:
  provider: ollama           # ollama | openai_compatible
  name: llama3.1:8b
  temperature: 0.4
  fallback_provider: openai_compatible   # optional
tools: [local_docs]          # only listed tools are granted (scoped)
memory_scope: task           # project | department | agent | task
retry: { max_attempts: 3, backoff_seconds: 2 }
escalation: { after_attempts: 3, to: mediator_hr }
system_prompt: |
  You are a Research Worker. You handle ONE narrow subtask and return ONLY the
  requested deliverable...
```

### Add a new agent (no code changes)

1. Drop a new file in `config/agents/`, e.g. `research_worker_4.yaml`.
2. Add its id to the relevant department's `members` in `config/departments.yaml`.
3. `mas agents list` — it appears immediately. Managers can now delegate to it.

### Use a cloud model for one agent

Set in `.env`:
```bash
OPENAI_BASE_URL=https://openrouter.ai/api/v1
OPENAI_API_KEY=sk-...
```
Then set `model.provider: openai_compatible` (and `model.name`) on any agent, or keep
`provider: ollama` and add `fallback_provider: openai_compatible` to fail over on errors.

## Dashboard

`mas serve` starts a read-only FastAPI dashboard:
- **Org chart** rendered from the configs.
- **Projects** list and per-project view with a **live task tree** and **streaming logs**.
- **Failures** and **diagnoses** tables.

## Docker

```bash
docker compose up -d --build
docker compose exec ollama ollama pull llama3.1:8b
docker compose exec ollama ollama pull nomic-embed-text
docker compose exec app mas init
docker compose exec app mas run "Compare SQLite vs Postgres for a small app"
# dashboard at http://localhost:8000
```

## Project layout

```
config/            settings.yaml, departments.yaml, agents/*.yaml  (the org chart, as data)
src/mas/           core package
  agent.py         the single generic Agent (config-driven)
  orchestrator.py  Coordinator -> departments -> Mediator/Innovator -> Synthesis
  departments/     generic runner + research/development/security_qa wrappers
  providers/       ollama + openai_compatible + registry (with fallback)
  tools/           local_docs (RAG), file_io (artifacts), web_search (stub)
  db.py, schema.sql, models.py, memory.py, failure.py, cli.py
dashboard/         FastAPI read-only UI (templates + static)
data/sample_docs/  seed corpus for the Librarian
artifacts/         generated code, per project
```

## Storage

Everything is in one SQLite file (`data/mas.db`): projects, tasks, structured task
packets, logs, failures, diagnoses, the Librarian's documents/embeddings, and scoped
memory. Inspect it with any SQLite browser.

## Troubleshooting

- **`Skipped doc seeding` / embedding errors** — Ollama isn't running or
  `nomic-embed-text` isn't pulled. Start Ollama and re-run `mas init`.
- **An agent keeps failing with `output_parse_error`** — small models occasionally emit
  imperfect JSON. The agent retries automatically; check `mas failures <id>` for the
  Mediator's diagnosis. Lowering that agent's `temperature` helps.
- **Slow runs** — every agent is a model call; an 8B model on CPU is the bottleneck.
  Reduce subtasks, use a smaller/faster model per agent, or point heavy agents at a cloud
  fallback.
# MultiAgentWorkflow
