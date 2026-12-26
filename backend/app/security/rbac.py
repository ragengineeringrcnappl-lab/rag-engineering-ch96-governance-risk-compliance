"""Role-based (RBAC) and attribute-based (ABAC) access.

RBAC: each role grants a set of permissions. ABAC: a caller's cohorts and clearance must match the
product's user cohort and the classification of the record or source being read.
Synthetic demo identities live in data/fixtures/identities.json; production would use OIDC claims.
"""

from __future__ import annotations

import json
from pathlib import Path

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "product_owner": frozenset({"product.register", "product.update", "evidence.submit", "change.request",
                                "exception.request", "incident.report", "risk.create", "control.read", "report.read"}),
    "control_owner": frozenset({"evidence.review", "risk.create", "incident.report", "exception.request", "control.read", "report.read"}),
    "risk_approver": frozenset({"risk.accept", "exception.request", "exception.decide", "change.decide", "evidence.review",
                                "restricted.read", "report.read", "approval.queue", "control.read"}),
    "compliance_officer": frozenset({"exception.decide", "report.read", "approval.queue", "control.read"}),
    "auditor": frozenset({"audit.read", "pack.export", "report.read", "restricted.read", "control.read"}),
    "infosec_lead": frozenset({"risk.create", "incident.report", "report.read", "control.read"}),
    "data_steward": frozenset({"source.register", "evidence.submit", "incident.report", "control.read", "report.read"}),
    "platform_owner": frozenset({"product.lifecycle", "change.deploy", "report.read", "incident.report", "control.read"}),
}
# Every authenticated user may ask governed questions. The gate decides which products they may ask about.
BASE_PERMISSIONS = frozenset({"ask"})
CLASSIFICATION_RANK = {"public": 0, "internal": 1, "restricted": 2}
COHORT_OVERRIDE_ROLES = frozenset({"auditor", "risk_approver", "control_owner", "infosec_lead"})


def permissions_for(roles: list[str] | set[str] | frozenset[str]) -> frozenset[str]:
    granted = set(BASE_PERMISSIONS)
    for role in roles:
        granted |= ROLE_PERMISSIONS.get(role, frozenset())
    return frozenset(granted)


def has_permission(roles, permission: str) -> bool:
    return permission in permissions_for(roles)


def can_read_classification(clearance: str, classification: str) -> bool:
    return CLASSIFICATION_RANK.get(classification, 99) <= CLASSIFICATION_RANK.get(clearance, -1)


def cohort_allowed(claims: dict, product_cohort: str) -> bool:
    """ABAC: the caller belongs to the product's cohort, or holds a cross-cohort oversight role."""
    if product_cohort in claims.get("cohorts", []):
        return True
    return bool(COHORT_OVERRIDE_ROLES & set(claims.get("roles", [])))


def load_identities(path: str) -> dict[str, dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {entry["user_id"]: entry for entry in data["identities"]}
