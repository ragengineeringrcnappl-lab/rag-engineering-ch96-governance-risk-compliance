"""Ingestion pipeline: load the synthetic policy corpus, hash each source, chunk with LangChain's
recursive splitter, embed, and store chunks with their source id and classification.

Idempotent: a chunk is keyed by (source_id, chunk_index, embedding_model), so re-running is safe and
switching the embedding model (for example to Azure text-embedding-3-large) stores a separate set of vectors.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.ingestion.chunking import chunk_text


def load_corpus(path: str) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["sources"]


def content_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def vector_literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in vector) + "]"


def ingest_corpus(conn, embedder, model_id: str, sources: list[dict]) -> dict:
    """Store chunks for every source. Returns counts so the caller can report and audit them."""
    stored_sources = 0
    stored_chunks = 0
    for source in sources:
        chunks = chunk_text(source["text"])
        if not chunks:
            continue
        vectors = embedder.embed_documents(chunks)
        conn.execute(
            """INSERT INTO data.sources (source_id, title, owner, classification, lawful_basis, retention_days, content_sha256)
               VALUES (%s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (source_id) DO UPDATE SET content_sha256 = EXCLUDED.content_sha256, ingested_at = now()""",
            (source["source_id"], source["title"], source["owner"], source["classification"], source["lawful_basis"],
             source["retention_days"], content_sha256(source["text"])),
        )
        for index, (chunk, vector) in enumerate(zip(chunks, vectors)):
            cur = conn.execute(
                """INSERT INTO data.chunks (source_id, chunk_index, classification, title, content, embedding, embedding_model)
                   VALUES (%s, %s, %s, %s, %s, %s::vector, %s)
                   ON CONFLICT (source_id, chunk_index, embedding_model) DO NOTHING""",
                (source["source_id"], index, source["classification"], source["title"], chunk,
                 vector_literal(vector), model_id),
            )
            stored_chunks += cur.rowcount
        stored_sources += 1
    return {"sources_processed": stored_sources, "chunks_stored": stored_chunks, "embedding_model": model_id}
