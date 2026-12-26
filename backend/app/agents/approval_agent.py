"""Agent 8 - Approval queue. Lists every decision waiting for a person (exceptions, changes, material risk
acceptances, evidence reviews) and says whether the caller may act on it under separation of duties.
The queue shows the self-approval cases too, flagged as not actionable, so reviewers see why.
"""

from __future__ import annotations

from app.governance import repository as repo
from app.governance.core import Actor, require
from app.governance.sod import can_accept_risk, can_approve_change, can_approve_exception, can_review_evidence


def _eligibility(kind: str, item: dict, product_owner: str, actor: Actor) -> tuple[bool, str]:
    roles = set(actor.roles)
    if kind == "exception":
        v = can_approve_exception(approver_id=actor.user_id, approver_roles=roles, requester_id=item["requested_by"],
                                 product_owner_id=product_owner, material=item["material"])
    elif kind == "change":
        v = can_approve_change(approver_id=actor.user_id, approver_roles=roles, requester_id=item["requested_by"],
                               product_owner_id=product_owner, material=True)
    elif kind == "risk_acceptance":
        v = can_accept_risk(approver_id=actor.user_id, approver_roles=roles, risk_owner_id=item["requested_by"],
                            product_owner_id=product_owner, material=True)
    else:
        v = can_review_evidence(reviewer_id=actor.user_id, reviewer_roles=roles, collector_id=item["requested_by"])
    return v.allowed, v.message


def queue(deps, actor: Actor, product_id: str | None) -> list[dict]:
    require(actor, "approval.queue")
    with deps.pool.connection() as conn:
        items = repo.approval_queue(conn, product_id)
        owners = {i["product_id"]: repo.get_product(conn, i["product_id"])["owner"] for i in items}
    out = []
    for item in items:
        can_act, reason = _eligibility(item["kind"], item, owners[item["product_id"]], actor)
        out.append({**item, "actor_can_decide": can_act, "reason": reason})
    return out
