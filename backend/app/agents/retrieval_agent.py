"""Data-plane Agent 3 - Retrieval. Vector search (pgvector, cosine distance) restricted to the product's
approved sources (lineage) and to the classifications the caller may read (clearance). The embedding
model filter keeps offline hashing vectors and Azure vectors apart.
"""

from __future__ import annotations

from app.ingestion.pipeline import vector_literal
from app.security.rbac import CLASSIFICATION_RANK


def allowed_classifications(clearance: str) -> list[str]:
    limit = CLASSIFICATION_RANK.get(clearance, -1)
    return [name for name, rank in CLASSIFICATION_RANK.items() if rank <= limit]


def run(state: dict, deps) -> dict:
    product = state["product"]
    approved = list(product["approved_sources"])
    classes = allowed_classifications((state.get("claims") or {}).get("clearance", "public"))
    if not approved or not classes:
        return {"passages": [], "allowed": False, "reason_code": "NO_APPROVED_EVIDENCE"}
    query_vector = deps.embedder.embed_query(state["question"])
    literal = vector_literal(query_vector)
    with deps.pool.connection() as conn:
        rows = conn.execute(
            """SELECT c.source_id, c.chunk_index, c.title, c.classification, c.content,
                      1 - (c.embedding <=> %s::vector) AS score
               FROM data.chunks c
               WHERE c.source_id = ANY(%s) AND c.classification = ANY(%s) AND c.embedding_model = %s
               ORDER BY c.embedding <=> %s::vector
               LIMIT %s""",
            (literal, approved, classes, deps.embedding_model, literal, state.get("top_k", 4)),
        ).fetchall()
    passages = [
        {"source_id": r["source_id"], "chunk_index": r["chunk_index"], "title": r["title"],
         "classification": r["classification"], "content": r["content"], "score": round(float(r["score"]), 4)}
        for r in rows
    ]
    if not passages:
        return {"passages": [], "allowed": False, "reason_code": "NO_APPROVED_EVIDENCE"}
    return {"passages": passages, "allowed": True, "reason_code": "ALLOWED"}
