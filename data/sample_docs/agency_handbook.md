# Agency Handbook (internal)

This document describes how the multi-agent "agency" operates so the Librarian can answer
questions about internal process from the local corpus.

## Chain of command
The Main Coordinator receives every request, writes a brief, and selects departments.
Work always flows through a department manager — no worker is assigned directly by the
Coordinator. Workers return a single deliverable each and never delegate.

## Review policy
- Research deliverables are gated by the Skeptic / Fact-Checker.
- Development deliverables are gated by three Security/QA reviewers: Security, Code
  Quality, and Prompt Safety. A deliverable with any unresolved medium-or-higher issue is
  sent back for one revision before the run continues.

## Failure policy
Every agent retries with backoff. After repeated failure a task is escalated to the
Mediator/HR agent, which classifies the root cause (prompt, tool, model, API, scope, or
output-parsing) and recommends a fix. The Innovator reviews recurring failures across a
run and proposes process improvements.

## Models
By default every agent runs on a local Ollama model. An OpenAI-compatible endpoint can be
configured as an optional fallback per agent.
