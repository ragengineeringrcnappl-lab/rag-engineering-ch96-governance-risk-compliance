"""Data-plane Agent 2 - Production gate. Before any answer, the product must exist, the caller must belong
to the product's cohort (ABAC), the product must be `live`, and the same gate function the control plane
uses must pass right now (required controls, owner, no critical finding, no pending change).
Denials carry a stable reason code and the gate checks, so the UI can show why.
"""

from __future__ import annotations

from app.governance import repository as repo
from app.security.rbac import cohort_allowed


def run(state: dict, deps) -> dict:
    product_id = state["product_id"]
    claims = state.get("claims") or {}
    with deps.pool.connection() as conn:
        facts = repo.gate_facts(conn, product_id)
    if facts is None:
        return {"allowed": False, "reason_code": "PRODUCT_NOT_FOUND", "gate": None, "product": None}
    product, gate = facts["product"], facts["gate"]
    summary = gate.as_dict()
    if not cohort_allowed(claims, product["user_cohort"]):
        return {"allowed": False, "reason_code": "NOT_COHORT", "gate": summary, "product": product}
    if product["lifecycle_state"] != "live":
        return {"allowed": False, "reason_code": "PRODUCT_NOT_LIVE", "gate": summary, "product": product}
    if deps.flags["enforce_production_gate"] and not gate.passed:
        return {"allowed": False, "reason_code": "GATE_BLOCKED", "gate": summary, "product": product}
    return {"allowed": True, "reason_code": "ALLOWED", "gate": summary, "product": product}
