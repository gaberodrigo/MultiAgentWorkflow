"""Document ingestion for the Librarian: chunk text and store embeddings."""
from __future__ import annotations

from pathlib import Path

from .db import Database
from .providers.registry import ProviderRegistry
from .tools.local_docs import embedding_to_blob


def chunk_text(text: str, max_chars: int = 700, overlap: int = 100) -> list[str]:
    text = text.strip()
    if not text:
        return []
    chunks, start = [], 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks


def ingest_document(
    db: Database, registry: ProviderRegistry, title: str, source: str, content: str
) -> int:
    doc_id = db.insert(
        "INSERT INTO documents(title, source, content) VALUES (?,?,?)",
        (title, source, content),
    )
    for i, chunk in enumerate(chunk_text(content)):
        vec = registry.embed(chunk)
        db.insert(
            "INSERT INTO doc_chunks(document_id, chunk_index, chunk_text, embedding) VALUES (?,?,?,?)",
            (doc_id, i, chunk, embedding_to_blob(vec)),
        )
    return doc_id


def ingest_path(db: Database, registry: ProviderRegistry, path: Path) -> int:
    content = path.read_text(errors="replace")
    return ingest_document(db, registry, title=path.stem, source=path.name, content=content)


def seed_sample_docs(db: Database, registry: ProviderRegistry, sample_dir: Path) -> int:
    count = 0
    for path in sorted(sample_dir.glob("*")):
        if path.is_file() and path.suffix in (".md", ".txt"):
            ingest_path(db, registry, path)
            count += 1
    return count
