"""Separation of duties (SoD). Pure checks that every approval path must pass.

Three personas are kept apart: the product owner (implementation), the control owner
(evidence review) and the approver (risk acceptance, exceptions, change approval).
A person may never approve a decision they requested, own, or collected evidence for.
"""

from __future__ import annotations

from dataclasses import dataclass

APPROVER_ROLES = frozenset({"risk_approver"})
NON_MATERIAL_APPROVER_ROLES = frozenset({"risk_approver", "compliance_officer"})
REVIEWER_ROLES = frozenset({"control_owner", "risk_approver"})


@dataclass(frozen=True)
class SodResult:
    allowed: bool
    reason_code: str
    message: str


def _ok() -> SodResult:
    return SodResult(True, "ALLOWED", "approval permitted")


def _deny(code: str, message: str) -> SodResult:
    return SodResult(False, code, message)


def can_approve_exception(
    *,
    approver_id: str,
    approver_roles: set[str] | frozenset[str],
    requester_id: str,
    product_owner_id: str,
    material: bool,
) -> SodResult:
    allowed_roles = APPROVER_ROLES if material else NON_MATERIAL_APPROVER_ROLES
    if not allowed_roles & set(approver_roles):
        return _deny("SOD_AUTHORITY", "approver lacks the authority required for this exception")
    if approver_id == requester_id:
        return _deny("SOD_SELF_APPROVAL", "requester cannot approve their own exception")
    if material and approver_id == product_owner_id:
        return _deny("SOD_OWNER_APPROVAL", "product owner cannot approve their own material exception")
    return _ok()


def can_accept_risk(
    *,
    approver_id: str,
    approver_roles: set[str] | frozenset[str],
    risk_owner_id: str,
    product_owner_id: str,
    material: bool,
) -> SodResult:
    if "risk_approver" not in approver_roles:
        return _deny("SOD_AUTHORITY", "only a risk approver can accept risk")
    if material and approver_id in (risk_owner_id, product_owner_id):
        return _deny(
            "SOD_OWNER_APPROVAL",
            "material risk acceptance must be made by an authorized role independent of the implementation owner",
        )
    return _ok()


def can_review_evidence(*, reviewer_id: str, reviewer_roles: set[str] | frozenset[str], collector_id: str) -> SodResult:
    if not REVIEWER_ROLES & set(reviewer_roles):
        return _deny("SOD_AUTHORITY", "only a control owner or risk approver can review evidence")
    if reviewer_id == collector_id:
        return _deny("SOD_SELF_REVIEW", "evidence cannot be reviewed by the person who collected it")
    return _ok()


def can_approve_change(
    *,
    approver_id: str,
    approver_roles: set[str] | frozenset[str],
    requester_id: str,
    product_owner_id: str,
    material: bool,
) -> SodResult:
    if "risk_approver" not in approver_roles:
        return _deny("SOD_AUTHORITY", "only a risk approver can approve a change")
    if approver_id == requester_id:
        return _deny("SOD_SELF_APPROVAL", "requester cannot approve their own change")
    if material and approver_id == product_owner_id:
        return _deny("SOD_OWNER_APPROVAL", "product owner cannot approve a change to a material product")
    return _ok()
