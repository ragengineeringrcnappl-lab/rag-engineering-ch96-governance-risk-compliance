"""Data plane API: governed questions about approved products, plus the ingestion pipeline for the synthetic
policy corpus. Every question runs through the LangGraph workflow in app/workflows/query_graph.py and is
audited, including refusals.

Run: uvicorn app.data_plane.api:app --port 8000
Docs: http://localhost:8000/docs  (Swagger)
"""

from __future__ import annotations

import secrets
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.agents import ingestion_agent
from app.audit.store import AuditStore
from app.config import load_settings
from app.feature_flags import load_flags
from app.ingestion.pipeline import ingest_corpus, load_corpus
from app.governance import repository as repo
from app.governance.core import Actor, GovError
from app.llm.answerer import build_answerer
from app.llm.embeddings import build_embedder
from app.models import AskRequest, AskResponse, ErrorBody, HealthOut
from app.runtime import Deps
from app.security.tokens import TokenError, verify_token
from app.workflows.query_graph import build_query_graph

SERVICE = "data-plane"
STATUS_FOR_REASON = {
    "UNAUTHENTICATED": 401,
    "PRODUCT_NOT_FOUND": 404,
    "NOT_COHORT": 403,
    "PRODUCT_NOT_LIVE": 409,
    "GATE_BLOCKED": 409,
    "NO_APPROVED_EVIDENCE": 422,
    "CITATION_OUT_OF_SCOPE": 422,
    "NO_ANSWER": 422,
}
ERRORS = {
    401: {"model": ErrorBody, "description": "Missing, malformed or expired bearer token."},
    403: {"model": ErrorBody, "description": "The caller is outside the product's cohort (ABAC). Refusal is audited."},
    404: {"model": ErrorBody, "description": "Unknown product."},
    409: {"model": ErrorBody, "description": "Product is not live, or the production gate is blocked. Refusal is audited."},
    422: {"model": ErrorBody, "description": "No approved evidence matched the question, the answer was withheld as ungrounded, or it cited a source out of scope."},
}
TAGS = [
    {"name": "ask", "description": "Governed questions. Passes identity, the production gate, lineage-restricted retrieval, generation and citation checks."},
    {"name": "products", "description": "Products the caller can see, with the live gate result."},
    {"name": "ingestion", "description": "Synthetic policy corpus ingestion: chunking, embedding and storage in pgvector."},
    {"name": "sources", "description": "Approved source registry with classification, lawful basis and retention."},
    {"name": "health", "description": "Liveness and index status."},
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    flags = load_flags()
    pool = ConnectionPool(settings.database_url, min_size=1, max_size=10, open=True, timeout=30,
                          kwargs={"row_factory": dict_row})
    embedder = build_embedder(settings, flags)
    embedding_model = settings.embedding_model_id if flags["azure_embeddings_enabled"] else "local-hash-1536"
    deps = Deps(service=SERVICE, settings=settings, flags=flags, pool=pool, audit=AuditStore(pool),
                embedder=embedder, answerer=build_answerer(flags), embedding_model=embedding_model)
    app.state.deps = deps
    app.state.graph = build_query_graph(deps)
    if settings.ingest_on_start:
        with pool.connection() as conn:
            if conn.execute("SELECT count(*) AS n FROM data.chunks WHERE embedding_model = %s", (embedding_model,)).fetchone()["n"] == 0:
                ingest_corpus(conn, embedder, embedding_model, load_corpus(settings.corpus_path))
    yield
    pool.close()


app = FastAPI(
    title="Financial Services RAG Governance Workbench — Data Plane",
    version="1.0.0",
    summary="Governed questions over approved policy sources, and ingestion (Chapter 96).",
    description=(
        "Answers questions about a RAG product only when the control plane's production gate passes for that product, "
        "the caller belongs to the product's cohort, and the cited sources are approved for that product and readable "
        "at the caller's clearance. Every question is audited without its text."
    ),
    openapi_tags=TAGS,
    lifespan=lifespan,
)


@app.exception_handler(GovError)
async def governance_error(_: Request, exc: GovError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail, "reason_code": exc.reason_code})


def _actor(request: Request, authorization: str | None) -> Actor:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        claims = verify_token(authorization.removeprefix("Bearer ").strip(), request.app.state.deps.settings.identity_secret)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return Actor.from_claims(claims)


def current_actor(request: Request,
                  authorization: Annotated[str | None, Header(description="`Bearer <token>` issued by the control plane")] = None) -> Actor:
    return _actor(request, authorization)


Who = Annotated[Actor, Depends(current_actor)]


def deps_of(request: Request) -> Deps:
    return request.app.state.deps


DepsDep = Annotated[Deps, Depends(deps_of)]


@app.get("/health", tags=["health"], response_model=HealthOut, summary="Liveness probe")
def health() -> HealthOut:
    return HealthOut(status="ok", service=SERVICE)


@app.post("/v1/ask", tags=["ask"], response_model=AskResponse,
          responses={200: {"model": AskResponse, "description": "Answer with citations."}, **ERRORS},
          summary="Ask a governed question about one product",
          description="Runs identity, gate, retrieval, generation, citation verification and audit as one LangGraph workflow. "
                      "Refusals return the same body shape with `allowed: false` and a reason code.")
async def ask(body: AskRequest, request: Request, authorization: Annotated[str | None, Header()] = None) -> JSONResponse:
    request_id = request.headers.get("x-request-id") or f"ask-{secrets.token_hex(6)}"
    token = (authorization or "").removeprefix("Bearer ").strip()
    state = {"request_id": request_id, "token": token, "product_id": body.product_id, "question": body.question,
             "top_k": body.top_k}
    result = await request.app.state.graph.ainvoke(state)
    allowed = bool(result.get("allowed"))
    reason = result.get("reason_code", "ALLOWED")
    if allowed and not result.get("answer"):
        allowed, reason = False, "NO_ANSWER"
    payload = AskResponse(
        request_id=request_id,
        allowed=allowed,
        reason_code=reason,
        product_id=body.product_id,
        answer=result.get("answer") if allowed else None,
        citations=result.get("citations", []) if allowed else [],
        gate=(result.get("gate") or None),
        model_id=result.get("model_id"),
    ).model_dump()
    if reason == "UNAUTHENTICATED":
        status = 401
    elif allowed:
        status = 200
    else:
        status = STATUS_FOR_REASON.get(reason, 403)
    return JSONResponse(status_code=status, content=payload)


@app.get("/v1/products", tags=["products"], response_model=list[dict], responses={401: ERRORS[401]},
         summary="Products with their live gate status",
         description="Each product with lifecycle state, required controls, gate result and blockers. Shown to any signed-in caller so they can see why a product is unavailable.")
def products(actor: Who, deps: DepsDep) -> list[dict]:
    out = []
    with deps.pool.connection() as conn:
        for product in repo.list_products(conn):
            facts = repo.gate_facts(conn, product["product_id"])
            gate = facts["gate"]
            out.append({
                "product_id": product["product_id"],
                "name": product["name"],
                "domain": product["domain"],
                "user_cohort": product["user_cohort"],
                "criticality": product["criticality"],
                "lifecycle_state": product["lifecycle_state"],
                "approved_sources": product["approved_sources"],
                "gate_passed": gate.passed,
                "blockers": gate.blockers,
                "can_ask": product["user_cohort"] in actor.cohorts or bool({"auditor", "risk_approver", "control_owner", "infosec_lead"} & set(actor.roles)),
            })
    return out


@app.get("/v1/sources", tags=["sources"], response_model=list[dict], responses={401: ERRORS[401]},
         summary="Approved source registry", description="Sources with classification, owner, lawful basis, retention and chunk counts.")
def sources(actor: Who, deps: DepsDep) -> list[dict]:
    return ingestion_agent.status(deps)["sources"]


@app.post("/v1/ingest", tags=["ingestion"], response_model=dict, responses={401: ERRORS[401], 403: {"model": ErrorBody}},
          summary="Run the ingestion pipeline",
          description="Chunks, embeds and stores the synthetic policy corpus. Data stewards only; the run is audited with its counts.")
def ingest(actor: Who, deps: DepsDep, request: Request) -> dict:
    request_id = request.headers.get("x-request-id") or f"ing-{secrets.token_hex(6)}"
    return ingestion_agent.run_ingestion(deps, request_id, actor)


@app.get("/v1/ingest/status", tags=["ingestion"], response_model=dict, summary="Index status",
         description="Chunk counts per source for the active embedding model. Public so operators can check the index.")
def ingest_status(deps: DepsDep) -> dict:
    return ingestion_agent.status(deps)
