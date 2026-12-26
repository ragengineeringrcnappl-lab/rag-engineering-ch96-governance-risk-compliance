"""Data-plane Agent 6 - Ingestion. Runs the ingestion pipeline over the approved synthetic corpus. Only a data
steward may trigger it, and every run is recorded in the audit trail with its counts.
"""

from __future__ import annotations

from app.governance.core import Actor, governed, require
from app.ingestion.pipeline import ingest_corpus, load_corpus


def run_ingestion(deps, request_id: str, actor: Actor) -> dict:
    with governed(deps.audit, request_id=request_id, service="data-plane", actor=actor,
                  action="ingestion.run", resource="corpus:policy_corpus") as out:
        require(actor, "source.register")
        sources = load_corpus(deps.settings.corpus_path)
        with deps.pool.connection() as conn:
            result = ingest_corpus(conn, deps.embedder, deps.embedding_model, sources)
        out.detail.update(result)
        return result


def status(deps) -> dict:
    with deps.pool.connection() as conn:
        sources = conn.execute(
            """SELECT s.source_id, s.title, s.classification, s.owner, s.lawful_basis, s.retention_days,
                      COUNT(c.id) AS chunks
               FROM data.sources s LEFT JOIN data.chunks c ON c.source_id = s.source_id AND c.embedding_model = %s
               GROUP BY s.source_id ORDER BY s.source_id""",
            (deps.embedding_model,),
        ).fetchall()
    return {"embedding_model": deps.embedding_model, "sources": sources}

