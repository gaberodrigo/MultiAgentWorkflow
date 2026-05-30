"""Librarian tool: embedding similarity search over the local document corpus."""
from __future__ import annotations

import numpy as np

from .base import Tool, ToolContext


def embedding_to_blob(vec: list[float]) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def blob_to_embedding(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


class LocalDocsTool(Tool):
    name = "local_docs"
    description = "Search the local document corpus for passages relevant to a query."

    def __init__(self, top_k: int = 4):
        self.top_k = top_k

    def run(self, query: str, ctx: ToolContext) -> str:
        rows = ctx.db.query(
            "SELECT c.chunk_text, c.embedding, d.title, d.source "
            "FROM doc_chunks c JOIN documents d ON d.id = c.document_id "
            "WHERE c.embedding IS NOT NULL"
        )
        if not rows:
            return "LIBRARIAN: no documents in the local corpus."

        q_vec = np.asarray(ctx.registry.embed(query), dtype=np.float32)
        scored = []
        for r in rows:
            vec = blob_to_embedding(r["embedding"])
            scored.append((_cosine(q_vec, vec), r))
        scored.sort(key=lambda x: x[0], reverse=True)

        out_lines = [f"LIBRARIAN: top {min(self.top_k, len(scored))} passages for: {query}"]
        for score, r in scored[: self.top_k]:
            src = r["source"] or r["title"]
            out_lines.append(f"\n[{score:.2f}] ({src}) {r['chunk_text'].strip()}")
        return "\n".join(out_lines)
