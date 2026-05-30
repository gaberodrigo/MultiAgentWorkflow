"""Sandboxed artifact writing for Development workers (no code execution)."""
from __future__ import annotations

from pathlib import Path

from .base import Tool, ToolContext


def project_artifacts_dir(ctx: ToolContext) -> Path:
    base = ctx.settings.artifacts_dir / f"project_{ctx.project_id or 0}"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _safe_path(base: Path, filename: str) -> Path:
    """Resolve filename under base, refusing any path traversal."""
    candidate = (base / filename.lstrip("/")).resolve()
    base_resolved = base.resolve()
    if base_resolved != candidate and base_resolved not in candidate.parents:
        raise ValueError(f"unsafe artifact path: {filename!r}")
    return candidate


def write_artifact(ctx: ToolContext, filename: str, content: str) -> Path:
    base = project_artifacts_dir(ctx)
    safe_name = filename.strip() or "deliverable.txt"
    path = _safe_path(base, safe_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


class FileIOTool(Tool):
    name = "file_io"
    description = "Write generated code/files to the project's artifacts directory (no execution)."

    def run(self, query: str, ctx: ToolContext) -> str:
        base = project_artifacts_dir(ctx)
        files = sorted(p.name for p in base.glob("**/*") if p.is_file())
        if not files:
            return f"No artifacts yet in {base}."
        return "Artifacts:\n" + "\n".join(f"- {f}" for f in files)
