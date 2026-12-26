"""Control plane API: identity, product registry, control catalogue and matrix, evidence, risk register,
exceptions, change reassessment, incidents and findings, approvals, compliance posture, the hash-chained
audit trail and audit evidence packs. Governed writes go through the agents in app/agents/.

Run: uvicorn app.control_plane.api:app --port 8001
Docs: http://localhost:8001/docs (Swagger)  http://localhost:8001/redoc
"""

from __future__ import annotations

import json
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.agents import (
    approval_agent,
    audit_pack_agent,
    change_agent,
    control_agent,
    evidence_agent,
    exception_agent,
    incident_agent,
    posture_agent,
    product_registry_agent,
    risk_agent,
)
from app.audit.store import AuditStore
from app.config import load_settings
from app.feature_flags import load_flags
from app.governance import repository as repo
from app.governance.core import Actor, GovError
from app.models import (
    ApprovalItem,
    ChangeCreate,
    ChangeOut,
    ControlOut,
    CriticalityIn,
    DecisionIn,
    ErrorBody,
    EvidenceCreate,
    EvidenceOut,
    EvidenceReview,
    ExceptionCreate,
    ExceptionOut,
    FindingOut,
    HealthOut,
    IncidentCreate,
    IncidentOut,
    IncidentResolve,
    LifecycleIn,
    LoginRequest,
    PackOut,
    PackRequest,
    ProductCreate,
    ProductOut,
    RiskAccept,
    RiskCreate,
    RiskOut,
    TokenResponse,
)
from app.runtime import Deps
from app.security.rbac import load_identities
from app.security.tokens import TokenError, issue_token, verify_token

SERVICE = "control-plane"
ERRORS = {
    401: {"model": ErrorBody, "description": "Missing, malformed or expired bearer token."},
    403: {"model": ErrorBody, "description": "Permission denied, or a separation-of-duties rule refused the action."},
    404: {"model": ErrorBody, "description": "The referenced record does not exist."},
    409: {"model": ErrorBody, "description": "Conflict with the record's state, or the production gate is blocked."},
    422: {"model": ErrorBody, "description": "A governance rule rejected the input."},
}
TAGS = [
    {"name": "auth", "description": "Demo identity login (synthetic users). Use OIDC claims in production."},
    {"name": "products", "description": "RAG product registry: owner, purpose, criticality and lifecycle. Moves to `live` run the production gate."},
    {"name": "controls", "description": "Control catalogue and the per-product control matrix."},
    {"name": "evidence", "description": "Immutable, content-addressed evidence and control-owner review."},
    {"name": "risks", "description": "Risk register: inherent and residual ratings, treatment, review dates and acceptance."},
    {"name": "exceptions", "description": "Time-boxed control exceptions with compensating controls. Expired ones become findings."},
    {"name": "changes", "description": "Model, prompt, retriever, index, corpus and access-policy changes that trigger reassessment."},
    {"name": "incidents", "description": "Incidents and near misses, with residual rating on resolution."},
    {"name": "findings", "description": "Remediation findings: expired exceptions, failed evidence, overdue risks, incidents."},
    {"name": "approvals", "description": "Approval queue with separation-of-duties eligibility per item."},
    {"name": "posture", "description": "Compliance posture by product, domain and control family, with PRD evaluation measures."},
    {"name": "audit", "description": "Hash-chained append-only audit trail, integrity verification and reproducible evidence packs."},
    {"name": "health", "description": "Liveness."},
]


def _seed(app: FastAPI) -> None:
    settings, pool = app.state.settings, app.state.pool
    corpus = json.loads(Path(settings.corpus_path).read_text(encoding="utf-8"))["sources"]
    with pool.connection() as conn:
        repo.seed_catalogue(conn, settings.catalogue_path)
        seeded = repo.seed_fixtures(conn, settings.products_fixture_path, settings.evidence_fixture_path, corpus) \
            if settings.seed_on_start else False
    if seeded:
        app.state.audit.record(request_id="seed-bootstrap", service=SERVICE, action="seed.bootstrap",
                               resource="fixtures", decision="allow", reason_code="BOOTSTRAP",
                               detail={"fixtures": ["products_seed", "evidence_seed"], "synthetic": True})


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    pool = ConnectionPool(settings.database_url, min_size=1, max_size=10, open=True, timeout=30,
                          kwargs={"row_factory": dict_row})
    app.state.settings = settings
    app.state.pool = pool
    app.state.flags = load_flags()
    app.state.audit = AuditStore(pool)
    app.state.identities = load_identities(settings.identity_fixture_path)
    app.state.deps = Deps(service=SERVICE, settings=settings, flags=app.state.flags, pool=pool, audit=app.state.audit,
                          identities=app.state.identities)
    _seed(app)
    yield
    pool.close()


app = FastAPI(
    title="Financial Services RAG Governance Workbench — Control Plane",
    version="1.0.0",
    summary="Product registry, controls, evidence, risk register, exceptions, change reassessment and audit (Chapter 96).",
    description=(
        "The control plane records what each RAG product is, which controls it needs, what evidence proves those "
        "controls, which risks it carries and who approved what. Every governed action writes an audit row, including "
        "denials. Data is synthetic. Separation of duties is enforced: product owners cannot approve their own material "
        "exceptions, and evidence cannot be reviewed by its collector."
    ),
    openapi_tags=TAGS,
    lifespan=lifespan,
)


@app.exception_handler(GovError)
async def governance_error(_: Request, exc: GovError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail, "reason_code": exc.reason_code})


def current_actor(request: Request,
                  authorization: Annotated[str | None, Header(description="`Bearer <token>` from /v1/auth/login")] = None) -> Actor:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        claims = verify_token(authorization.removeprefix("Bearer ").strip(), request.app.state.settings.identity_secret)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return Actor.from_claims(claims)


Who = Annotated[Actor, Depends(current_actor)]


def deps_of(request: Request) -> Deps:
    return request.app.state.deps


DepsDep = Annotated[Deps, Depends(deps_of)]


def rid(request: Request) -> str:
    return request.headers.get("x-request-id") or f"req-{secrets.token_hex(6)}"


# ----- health and auth ------------------------------------------------------
@app.get("/health", tags=["health"], response_model=HealthOut, summary="Liveness probe",
         description="Returns ok when the process is serving requests. The database is checked by the compose healthcheck.")
def health() -> HealthOut:
    return HealthOut(status="ok", service=SERVICE)


@app.post("/v1/auth/login", tags=["auth"], response_model=TokenResponse, responses={404: ERRORS[404]},
          summary="Sign in as a synthetic demo identity",
          description="Issues an HMAC-signed bearer token with roles, domain, cohorts and clearance. Demo only; "
                      "disabled when DEMO_IDENTITY_ENABLED is false.")
def login(body: LoginRequest, request: Request) -> TokenResponse:
    settings = request.app.state.settings
    if not settings.demo_identity_enabled:
        raise HTTPException(status_code=404, detail="demo identities are disabled")
    identity = request.app.state.identities.get(body.user_id)
    if identity is None:
        raise HTTPException(status_code=404, detail=f"unknown demo identity '{body.user_id}'")
    claims = {"sub": identity["user_id"], "roles": identity["roles"], "domain": identity["domain"],
              "cohorts": identity["cohorts"], "clearance": identity["clearance"]}
    token = issue_token(claims, settings.identity_secret, settings.token_ttl_seconds)
    return TokenResponse(access_token=token, expires_in=settings.token_ttl_seconds, user_id=identity["user_id"],
                         display_name=identity["display_name"], roles=identity["roles"], domain=identity["domain"],
                         cohorts=identity["cohorts"], clearance=identity["clearance"])


@app.get("/v1/auth/me", tags=["auth"], response_model=dict, responses={401: ERRORS[401]},
         summary="Return the caller's claims", description="Echoes the roles, cohorts and clearance the token carries.")
def me(actor: Who) -> dict:
    return {"user_id": actor.user_id, "roles": list(actor.roles), "domain": actor.domain,
            "cohorts": list(actor.cohorts), "clearance": actor.clearance}


# ----- products -------------------------------------------------------------
@app.post("/v1/products", tags=["products"], status_code=201, response_model=ProductOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 409: ERRORS[409]},
          summary="Register a RAG product",
          description="Registers a product in `draft`. The caller becomes the accountable owner. Criticality is set later.")
def register_product(body: ProductCreate, actor: Who, deps: DepsDep, request: Request) -> dict:
    return product_registry_agent.register(deps, rid(request), actor, body.model_dump())


@app.get("/v1/products", tags=["products"], response_model=list[ProductOut], responses={401: ERRORS[401]},
         summary="List products", description="All registered RAG products with lifecycle state and required controls.")
def list_products(actor: Who, deps: DepsDep) -> list[dict]:
    with deps.pool.connection() as conn:
        return repo.list_products(conn)


@app.get("/v1/products/{product_id}", tags=["products"], response_model=ProductOut,
         responses={401: ERRORS[401], 404: ERRORS[404]}, summary="Get one product")
def get_product(product_id: str, actor: Who, deps: DepsDep) -> dict:
    with deps.pool.connection() as conn:
        product = repo.get_product(conn, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail=f"product {product_id} is not registered")
    return product


@app.post("/v1/products/{product_id}/criticality", tags=["products"], response_model=ProductOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 409: ERRORS[409], 422: ERRORS[422]},
          summary="Classify criticality and select required controls",
          description="Only the accountable owner classifies. The catalogue selects the required controls for the level.")
def classify_product(product_id: str, body: CriticalityIn, actor: Who, deps: DepsDep, request: Request) -> dict:
    return product_registry_agent.classify(deps, rid(request), actor, product_id, body.criticality)


@app.post("/v1/products/{product_id}/lifecycle", tags=["products"], response_model=ProductOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 409: ERRORS[409]},
          summary="Move a product through its lifecycle",
          description="Legal moves only. A move to `live` runs the production gate: owner, criticality, every required "
                      "control passing (or waived), no open critical finding and no change awaiting reassessment.")
def move_lifecycle(product_id: str, body: LifecycleIn, actor: Who, deps: DepsDep, request: Request) -> dict:
    return product_registry_agent.transition(deps, rid(request), actor, product_id, body.target_state)


# ----- controls -------------------------------------------------------------
@app.get("/v1/controls", tags=["controls"], response_model=list[ControlOut], responses={401: ERRORS[401]},
         summary="Control catalogue", description="Owner role, objective, applicability, test procedure, frequency, evidence type, validity and escalation route.")
def list_controls(actor: Who, deps: DepsDep) -> list[dict]:
    return control_agent.catalogue(deps)


@app.get("/v1/products/{product_id}/controls", tags=["controls"], response_model=dict,
         responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404]},
         summary="Control matrix for one product", description="Each required control with its status: pass, waived, missing, failed, pending_review or stale.")
def control_matrix(product_id: str, actor: Who, deps: DepsDep) -> dict:
    return control_agent.matrix(deps, actor, product_id)


# ----- evidence -------------------------------------------------------------
@app.post("/v1/evidence", tags=["evidence"], status_code=201, response_model=EvidenceOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 422: ERRORS[422]},
          summary="Attach evidence to a control",
          description="Stores the artifact once (content-addressed) and records the evidence as `pending` review. Evidence type must match the control.")
def submit_evidence(body: EvidenceCreate, actor: Who, deps: DepsDep, request: Request) -> dict:
    return evidence_agent.submit(deps, rid(request), actor, body.model_dump())


@app.get("/v1/evidence", tags=["evidence"], response_model=list[EvidenceOut], responses={401: ERRORS[401]},
         summary="List evidence", description="Evidence newest first, optionally for one product. Superseded rows are kept for history.")
def list_evidence(actor: Who, deps: DepsDep, product_id: str | None = None) -> list[dict]:
    return evidence_agent.list_for(deps, actor, product_id)


@app.get("/v1/evidence/{evidence_id}", tags=["evidence"], response_model=EvidenceOut,
         responses={401: ERRORS[401], 404: ERRORS[404]}, summary="Get one evidence record")
def get_evidence(evidence_id: str, actor: Who, deps: DepsDep) -> dict:
    with deps.pool.connection() as conn:
        row = repo.get_evidence(conn, evidence_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"evidence {evidence_id} does not exist")
    return evidence_agent._out(row)


@app.get("/v1/evidence/{evidence_id}/artifact", tags=["evidence"], response_model=dict,
         responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404]},
         summary="Resolve the artifact reference and verify its hash",
         description="Returns the evidence, the stored artifact, and `integrity_ok`, which is true only when the recomputed SHA-256 matches the reference.")
def resolve_evidence(evidence_id: str, actor: Who, deps: DepsDep) -> dict:
    return evidence_agent.resolve(deps, actor, evidence_id)


@app.post("/v1/evidence/{evidence_id}/review", tags=["evidence"], response_model=EvidenceOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 409: ERRORS[409]},
          summary="Control-owner review: pass or fail",
          description="A control owner records the result. The reviewer may not be the collector. A fail opens a remediation finding.")
def review_evidence(evidence_id: str, body: EvidenceReview, actor: Who, deps: DepsDep, request: Request) -> dict:
    return evidence_agent.review(deps, rid(request), actor, evidence_id, body.result, body.note)


# ----- risks ----------------------------------------------------------------
@app.post("/v1/risks", tags=["risks"], status_code=201, response_model=RiskOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 422: ERRORS[422]},
          summary="Register a risk",
          description="Inherent rating = likelihood x impact. Every risk needs an owner and a treatment; material risks also need a review date.")
def create_risk(body: RiskCreate, actor: Who, deps: DepsDep, request: Request) -> dict:
    return risk_agent.create(deps, rid(request), actor, body.model_dump())


@app.get("/v1/risks", tags=["risks"], response_model=list[RiskOut], responses={401: ERRORS[401], 403: ERRORS[403]},
         summary="List risks", description="Restricted risks are hidden from callers without restricted.read or restricted clearance.")
def list_risks(actor: Who, deps: DepsDep, product_id: str | None = None) -> list[dict]:
    return risk_agent.list_risks(deps, actor, product_id)


@app.post("/v1/risks/{risk_id}/accept", tags=["risks"], response_model=RiskOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 409: ERRORS[409]},
          summary="Accept a risk (separation of duties)",
          description="Material risks must be accepted by a risk approver who is not the risk owner or the product owner.")
def accept_risk(risk_id: str, body: RiskAccept, actor: Who, deps: DepsDep, request: Request) -> dict:
    residual = (body.residual_likelihood, body.residual_impact) if body.residual_likelihood and body.residual_impact else None
    return risk_agent.accept(deps, rid(request), actor, risk_id, residual)


# ----- exceptions -----------------------------------------------------------
@app.post("/v1/exceptions", tags=["exceptions"], status_code=201, response_model=ExceptionOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 422: ERRORS[422]},
          summary="Request a time-boxed control exception",
          description="Rationale, expiry (maximum 90 days) and compensating controls are required. Material exceptions need at least one compensating control.")
def request_exception(body: ExceptionCreate, actor: Who, deps: DepsDep, request: Request) -> dict:
    return exception_agent.request(deps, rid(request), actor, body.model_dump())


@app.get("/v1/exceptions", tags=["exceptions"], response_model=list[ExceptionOut], responses={401: ERRORS[401]},
         summary="List exceptions")
def list_exceptions(actor: Who, deps: DepsDep, product_id: str | None = None) -> list[dict]:
    return exception_agent.list_exceptions(deps, actor, product_id)


@app.post("/v1/exceptions/{exception_id}/decision", tags=["exceptions"], response_model=ExceptionOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 409: ERRORS[409]},
          summary="Approve or reject an exception",
          description="Self-approval and owner approval of a material exception are refused with SOD_SELF_APPROVAL or SOD_OWNER_APPROVAL, and the refusal is audited.")
def decide_exception(exception_id: str, body: DecisionIn, actor: Who, deps: DepsDep, request: Request) -> dict:
    return exception_agent.decide(deps, rid(request), actor, exception_id, body.decision)


# ----- changes ----------------------------------------------------------------
@app.post("/v1/changes", tags=["changes"], status_code=201, response_model=ChangeOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 422: ERRORS[422]},
          summary="Submit a change for risk reassessment",
          description="Submitting blocks the production gate and moves a live or approved product to `in_review`. Approval supersedes the evidence for the reassessed controls.")
def submit_change(body: ChangeCreate, actor: Who, deps: DepsDep, request: Request) -> dict:
    return change_agent.submit(deps, rid(request), actor, body.model_dump())


@app.get("/v1/changes", tags=["changes"], response_model=list[ChangeOut], responses={401: ERRORS[401]}, summary="List changes")
def list_changes(actor: Who, deps: DepsDep, product_id: str | None = None) -> list[dict]:
    return change_agent.list_changes(deps, actor, product_id)


@app.post("/v1/changes/{change_id}/decision", tags=["changes"], response_model=ChangeOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 409: ERRORS[409]},
          summary="Approve or reject a change", description="The requester and, for material products, the product owner cannot approve.")
def decide_change(change_id: str, body: DecisionIn, actor: Who, deps: DepsDep, request: Request) -> dict:
    return change_agent.decide(deps, rid(request), actor, change_id, body.decision)


@app.post("/v1/changes/{change_id}/deploy", tags=["changes"], response_model=ChangeOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 409: ERRORS[409]},
          summary="Deploy an approved change",
          description="Refused until every reassessed control has passing evidence tied to this change and reviewed by someone else.")
def deploy_change(change_id: str, actor: Who, deps: DepsDep, request: Request) -> dict:
    return change_agent.deploy(deps, rid(request), actor, change_id)


# ----- incidents and findings -------------------------------------------------
@app.post("/v1/incidents", tags=["incidents"], status_code=201, response_model=IncidentOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 422: ERRORS[422]},
          summary="Report an incident or near miss",
          description="High or critical incidents open a remediation finding. Describe events without customer personal data.")
def report_incident(body: IncidentCreate, actor: Who, deps: DepsDep, request: Request) -> dict:
    return incident_agent.report(deps, rid(request), actor, body.model_dump())


@app.get("/v1/incidents", tags=["incidents"], response_model=list[IncidentOut], responses={401: ERRORS[401]}, summary="List incidents")
def list_incidents(actor: Who, deps: DepsDep, product_id: str | None = None) -> list[dict]:
    return incident_agent.list_incidents(deps, actor, product_id)


@app.post("/v1/incidents/{incident_id}/resolve", tags=["incidents"], response_model=IncidentOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404], 409: ERRORS[409]},
          summary="Resolve an incident and record its residual rating")
def resolve_incident(incident_id: str, body: IncidentResolve, actor: Who, deps: DepsDep, request: Request) -> dict:
    return incident_agent.resolve(deps, rid(request), actor, incident_id, body.resolution, body.residual_rating)


@app.get("/v1/findings", tags=["findings"], response_model=list[FindingOut], responses={401: ERRORS[401]},
         summary="List findings (remediation actions)",
         description="Refreshes expired exceptions and overdue risks first. `evaluate_at` ages the clock for demonstrations and tests; it is refused when ENVIRONMENT=production.")
def list_findings(actor: Who, deps: DepsDep, request: Request, product_id: str | None = None,
                  evaluate_at: Annotated[datetime | None, Query(description="Evaluate the clock at this time (non-production only).")] = None) -> list[dict]:
    if evaluate_at and deps.settings.environment == "production":
        raise HTTPException(status_code=403, detail="evaluate_at is disabled in production")
    return incident_agent.list_findings(deps, actor, product_id, evaluate_at)


# ----- approvals and posture -------------------------------------------------
@app.get("/v1/approvals", tags=["approvals"], response_model=list[ApprovalItem], responses={401: ERRORS[401], 403: ERRORS[403]},
         summary="Approval queue", description="Pending exceptions, changes, material risk acceptances and evidence reviews, with separation-of-duties eligibility for the caller.")
def approvals(actor: Who, deps: DepsDep, product_id: str | None = None) -> list[dict]:
    return approval_agent.queue(deps, actor, product_id)


@app.get("/v1/posture", tags=["posture"], response_model=dict, responses={401: ERRORS[401], 403: ERRORS[403]},
         summary="Compliance posture", description="Gate status and control pass rate by product, domain and control family, with the PRD evaluation measures.")
def posture(actor: Who, deps: DepsDep, product_id: str | None = None) -> dict:
    return posture_agent.posture(deps, actor, product_id)


# ----- audit ------------------------------------------------------------------
@app.get("/v1/audit/events", tags=["audit"], response_model=list[dict], responses={401: ERRORS[401], 403: ERRORS[403]},
         summary="Read the audit trail", description="Newest first. Restricted payloads are redacted before storage, so none appear here.")
def audit_events(actor: Who, deps: DepsDep, limit: Annotated[int, Query(ge=1, le=500)] = 100, product_id: str | None = None) -> list[dict]:
    if not actor.can("audit.read"):
        raise GovError(403, "PERMISSION_DENIED", "role set does not grant 'audit.read'")
    return deps.audit.list_events(limit, product_id)


@app.get("/v1/audit/verify", tags=["audit"], response_model=dict, responses={401: ERRORS[401], 403: ERRORS[403]},
         summary="Verify the hash chain", description="Recomputes every row hash and checks each prev_hash link. Reports the first broken row.")
def verify_audit(actor: Who, deps: DepsDep) -> dict:
    if not actor.can("audit.read"):
        raise GovError(403, "PERMISSION_DENIED", "role set does not grant 'audit.read'")
    return deps.audit.verify()


@app.post("/v1/audit/packs", tags=["audit"], status_code=201, response_model=PackOut,
          responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404]},
          summary="Export a versioned evidence pack",
          description="Builds a canonical JSON pack at a snapshot time, stamps it with SHA-256 and stores the reference. Auditor only.")
def create_pack(body: PackRequest, actor: Who, deps: DepsDep, request: Request) -> dict:
    return audit_pack_agent.create(deps, rid(request), actor, body.product_id, body.as_of)


@app.get("/v1/audit/packs", tags=["audit"], response_model=list[PackOut], responses={401: ERRORS[401], 403: ERRORS[403]},
         summary="List exported evidence packs")
def list_packs(actor: Who, deps: DepsDep) -> list[dict]:
    return audit_pack_agent.list_packs(deps, actor)


@app.get("/v1/audit/packs/{pack_id}/verify", tags=["audit"], response_model=dict,
         responses={401: ERRORS[401], 403: ERRORS[403], 404: ERRORS[404]},
         summary="Reproduce a pack and compare hashes",
         description="Rebuilds the pack from its stored snapshot and reports whether the SHA-256 is reproduced.")
def verify_pack(pack_id: str, actor: Who, deps: DepsDep) -> dict:
    return audit_pack_agent.verify(deps, actor, pack_id)
