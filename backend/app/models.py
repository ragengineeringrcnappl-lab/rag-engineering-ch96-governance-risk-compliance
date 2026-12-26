"""Typed API contracts (Pydantic v2). The PRD data contracts are RAGProduct, ControlEvidence and RiskRecord.

Every field carries a description so the generated OpenAPI document (Swagger at /docs and the
UI's API reference page) explains the contract without reading the code.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Criticality = Literal["low", "medium", "high", "critical"]
LifecycleState = Literal["draft", "assessing", "evidence_pending", "in_review", "approved", "live", "retired"]
ChangeType = Literal["model", "prompt", "retriever", "index", "corpus", "access_policy"]
Treatment = Literal["mitigate", "accept", "transfer", "avoid"]
Classification = Literal["public", "internal", "restricted"]
EvidenceResult = Literal["pending", "pass", "fail"]


class ErrorBody(BaseModel):
    """Error envelope returned for every 4xx response."""

    model_config = ConfigDict(json_schema_extra={"example": {"detail": "requester cannot approve their own exception", "reason_code": "SOD_SELF_APPROVAL"}})
    detail: str = Field(description="Human-readable explanation, safe to show to the caller.")
    reason_code: str | None = Field(default=None, description="Stable machine-readable code such as SOD_SELF_APPROVAL or GATE_BLOCKED.")


class HealthOut(BaseModel):
    status: Literal["ok"] = Field(description="Service liveness.")
    service: str = Field(description="Service name.")


class LoginRequest(BaseModel):
    user_id: str = Field(description="Demo identity id, for example prod-lin or aud-patel.", examples=["prod-lin"])


class TokenResponse(BaseModel):
    access_token: str = Field(description="HMAC-signed bearer token. Send as `Authorization: Bearer <token>`.")
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Seconds until the token expires.")
    user_id: str
    display_name: str
    roles: list[str] = Field(description="RBAC roles granted to the caller.")
    domain: str = Field(description="ABAC business domain of the caller.")
    cohorts: list[str] = Field(description="ABAC user cohorts the caller belongs to.")
    clearance: Classification = Field(description="Highest classification the caller may read.")


class ProductCreate(BaseModel):
    product_id: str = Field(pattern=r"^[a-z0-9-]{3,40}$", description="Stable product identifier.", examples=["invops-assistant"])
    name: str = Field(min_length=3, max_length=120, description="Display name of the RAG product.")
    domain: str = Field(description="Business domain, for example investment_operations.")
    purpose: str = Field(min_length=10, description="Business purpose and what the assistant may and may not answer.")
    user_cohort: str = Field(description="Cohort of users allowed to ask the product.")
    approved_sources: list[str] = Field(default_factory=list, description="Source ids whose lineage is approved for this product.")
    model_versions: dict[str, str] = Field(default_factory=dict, description="Model and embedding versions in use.")


class ProductOut(BaseModel):
    """RAGProduct data contract."""

    product_id: str
    name: str
    domain: str
    purpose: str
    owner: str = Field(description="Accountable product owner id.")
    user_cohort: str
    criticality: Criticality | None = Field(description="Assigned criticality, null until classified.")
    lifecycle_state: LifecycleState
    approved_sources: list[str]
    model_versions: dict[str, Any]
    required_controls: list[str] = Field(description="Control ids selected for this product's criticality.")
    created_at: datetime
    updated_at: datetime


class CriticalityIn(BaseModel):
    criticality: Literal["low", "medium", "high", "critical"] = Field(description="Criticality classification; selects the required controls.")


class LifecycleIn(BaseModel):
    target_state: LifecycleState = Field(description="Requested lifecycle state. Moves to `live` run the production gate.")


class ControlOut(BaseModel):
    control_id: str
    family: str
    title: str
    objective: str
    owner_role: str
    applies_to: list[str]
    test_procedure: str
    frequency: Literal["per_change", "monthly", "quarterly", "annual"]
    evidence_type: str
    validity_days: int
    escalation_route: str


class ArtifactIn(BaseModel):
    evidence_type: str = Field(description="One of the catalogue evidence types, for example evaluation_run or source_lineage.")
    version: str = Field(min_length=1, description="Version of the artifact being evidenced, for example prompt v3.2 or index 2026-12-01.")
    artifact: dict[str, Any] = Field(description="The evidence payload. It is stored once, hashed and never changed.")


class EvidenceCreate(ArtifactIn):
    product_id: str
    control_id: str = Field(description="Control this evidence supports.")
    change_id: str | None = Field(default=None, description="Change request that this evidence answers, if any.")


class EvidenceOut(BaseModel):
    """ControlEvidence data contract."""

    evidence_id: str
    product_id: str
    control_id: str
    evidence_type: str
    artifact_ref: str = Field(description="Content-addressed reference artifact://sha256/<hex>.")
    version: str
    collected_at: datetime
    collected_by: str
    result: EvidenceResult
    reviewer: str | None
    reviewed_at: datetime | None
    review_note: str | None
    superseded: bool


class EvidenceReview(BaseModel):
    result: Literal["pass", "fail"] = Field(description="Control-owner pass or fail decision.")
    note: str = Field(min_length=3, description="Review note recorded with the decision.")


class RiskCreate(BaseModel):
    product_id: str
    scenario: str = Field(min_length=10, description="Risk scenario in one sentence.")
    category: str = Field(description="Risk category, for example model, data, access, operational or conduct.")
    likelihood: int = Field(ge=1, le=5, description="Likelihood from 1 (rare) to 5 (almost certain).")
    impact: int = Field(ge=1, le=5, description="Impact from 1 (minor) to 5 (severe).")
    controls: list[str] = Field(default_factory=list, description="Control ids that mitigate this risk.")
    owner_id: str = Field(description="Risk owner. Required for every risk.")
    treatment: Treatment = Field(description="Treatment decision. Required for every risk.")
    due_date: date = Field(description="Next review date. Required for material risks.")
    classification: Classification = Field(default="internal", description="Restricted risks are visible only to restricted.read roles.")


class RiskOut(BaseModel):
    """RiskRecord data contract."""

    risk_id: str
    product_id: str
    scenario: str
    category: str
    likelihood: int
    impact: int
    inherent_score: int
    inherent_rating: str
    controls: list[str]
    residual_score: int | None
    residual_rating: str | None
    owner_id: str
    treatment: str
    due_date: date
    status: str
    material: bool
    classification: str
    accepted_by: str | None
    accepted_at: datetime | None
    overdue: bool = Field(description="True when the review date has passed and the risk is still open.")


class RiskAccept(BaseModel):
    residual_likelihood: int | None = Field(default=None, ge=1, le=5, description="Residual likelihood after controls.")
    residual_impact: int | None = Field(default=None, ge=1, le=5, description="Residual impact after controls.")


class ExceptionCreate(BaseModel):
    product_id: str
    control_id: str
    rationale: str = Field(min_length=20, description="Why the control cannot be met now.")
    compensating_controls: list[str] = Field(default_factory=list, description="Control ids that compensate. Required for material exceptions.")
    expires_in_days: int = Field(ge=1, le=90, description="Days until the exception expires (maximum 90).")


class ExceptionOut(BaseModel):
    exception_id: str
    product_id: str
    control_id: str
    requested_by: str
    rationale: str
    compensating_controls: list[str]
    material: bool
    requested_at: datetime
    expires_at: datetime
    approval_authority: str
    approver_id: str | None
    approved_at: datetime | None
    status: Literal["requested", "approved", "rejected", "expired", "closed"]


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"] = Field(description="Approve or reject the pending request.")
    note: str | None = Field(default=None, description="Optional decision note.")


class ChangeCreate(BaseModel):
    product_id: str
    change_type: ChangeType = Field(description="Kind of change. Drives which controls must be reassessed.")
    description: str = Field(min_length=10, description="What changes, and why.")


class ChangeOut(BaseModel):
    change_id: str
    product_id: str
    change_type: str
    description: str
    requested_by: str
    required_reassessments: list[str]
    status: Literal["submitted", "approved", "rejected", "deployed"]
    reviewer_id: str | None
    decided_at: datetime | None
    deployed_at: datetime | None
    created_at: datetime


class IncidentCreate(BaseModel):
    product_id: str
    kind: Literal["incident", "near_miss"] = Field(description="Confirmed incident or near miss.")
    severity: Criticality
    summary: str = Field(min_length=10, description="What happened, with no customer personal data.")
    risk_id: str | None = Field(default=None, description="Risk this event relates to.")


class IncidentResolve(BaseModel):
    resolution: str = Field(min_length=10, description="How the event was resolved.")
    residual_rating: Literal["low", "medium", "high", "critical"] | None = Field(default=None, description="Residual rating after remediation.")


class IncidentOut(BaseModel):
    incident_id: str
    product_id: str
    kind: str
    severity: str
    summary: str
    reported_by: str
    risk_id: str | None
    residual_rating: str | None
    status: str
    resolution: str | None
    opened_at: datetime
    resolved_at: datetime | None


class FindingOut(BaseModel):
    finding_id: str
    product_id: str
    source_type: str
    source_ref: str
    title: str
    severity: str
    owner_id: str
    due_date: date
    status: str
    overdue: bool


class ApprovalItem(BaseModel):
    kind: Literal["exception", "change", "risk_acceptance", "evidence_review"]
    item_id: str
    product_id: str
    summary: str
    requested_by: str
    material: bool
    created_at: datetime | None
    actor_can_decide: bool = Field(description="True when the caller may decide this item under separation of duties.")
    reason: str = Field(description="Why the caller can or cannot decide it (the SoD rule text).")


class AskRequest(BaseModel):
    product_id: str = Field(description="The product whose approved sources may be searched.")
    question: str = Field(min_length=5, max_length=1000, description="Question about the product's policies.")
    top_k: int = Field(default=4, ge=1, le=8, description="Maximum passages to retrieve.")


class Citation(BaseModel):
    source_id: str
    title: str
    classification: str
    chunk_index: int
    score: float


class AskResponse(BaseModel):
    request_id: str
    allowed: bool
    reason_code: str = Field(description="ALLOWED, GATE_BLOCKED, NOT_COHORT, PRODUCT_NOT_FOUND, CLEARANCE_EXCLUDED, and others.")
    product_id: str
    answer: str | None
    citations: list[Citation]
    gate: dict[str, Any] | None = Field(description="Production gate result at the moment of the question.")
    model_id: str | None


class PackRequest(BaseModel):
    product_id: str | None = Field(default=None, description="Restrict the pack to one product; omit for the whole register.")
    as_of: datetime | None = Field(default=None, description="Snapshot time. Defaults to now; a fixed value makes the pack reproducible.")


class PackOut(BaseModel):
    pack_id: str
    as_of: datetime
    product_id: str | None
    sha256: str = Field(description="SHA-256 of the canonical pack content.")
    created_by: str
    created_at: datetime
    content: dict[str, Any] | None = None


class PackVerify(BaseModel):
    pack_id: str
    stored_sha256: str
    recomputed_sha256: str
    reproducible: bool
