"""Agent 2 - Control catalogue. Serves the control catalogue (owner, objective, test procedure, frequency,
evidence type, escalation route) and the per-product control matrix: which required controls pass today.
"""

from __future__ import annotations

from app.governance import repository as repo
from app.governance.core import Actor, GovError, require


def catalogue(deps) -> list[dict]:
    with deps.pool.connection() as conn:
        return repo.list_controls(conn)


def matrix(deps, actor: Actor, product_id: str) -> dict:
    require(actor, "control.read")
    with deps.pool.connection() as conn:
        facts = repo.gate_facts(conn, product_id)
        if facts is None:
            raise GovError(404, "PRODUCT_NOT_FOUND", f"product {product_id} is not registered")
        controls = repo.control_map(conn)
    gate = facts["gate"]
    rows = []
    for check in gate.checks:
        spec = controls[check.control_id]
        rows.append({
            "control_id": check.control_id,
            "family": spec["family"],
            "title": spec["title"],
            "owner_role": spec["owner_role"],
            "frequency": spec["frequency"],
            "status": check.status,
            "reason": check.reason,
            "evidence_id": check.evidence_id,
        })
    passing = sum(1 for r in rows if r["status"] in ("pass", "waived"))
    return {
        "product_id": product_id,
        "lifecycle_state": facts["product"]["lifecycle_state"],
        "gate_passed": gate.passed,
        "blockers": gate.blockers,
        "required": len(rows),
        "passing": passing,
        "controls": rows,
    }
