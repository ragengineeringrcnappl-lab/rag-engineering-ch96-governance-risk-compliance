"""Agent 6 - Change reassessment. A model, prompt, retriever, index, corpus or access-policy change
triggers reassessment of the controls in REASSESSMENT_MAP. Submitting the change supersedes the current
evidence for those controls and moves a live product to in_review, so the production gate blocks until
new evidence passes. Approval needs a risk approver who is not the requester (nor the product owner for
material products). Approval supersedes the evidence for the reassessed controls, and deployment needs every
reassessed control to have passing, independently reviewed evidence tied to this change.
"""

from __future__ import annotations

from app.governance import repository as repo
from app.governance.core import Actor, GovError, governed, require
from app.governance.rules import RuleViolation, reassessments_for
from app.governance.sod import can_approve_change


def _out(row: dict) -> dict:
    return {
        "change_id": row["change_id"],
        "product_id": row["product_id"],
        "change_type": row["change_type"],
        "description": row["description"],
        "requested_by": row["requested_by"],
        "required_reassessments": list(row["required_reassessments"]),
        "status": row["status"],
        "reviewer_id": row["reviewer_id"],
        "decided_at": row["decided_at"],
        "deployed_at": row["deployed_at"],
        "created_at": row["created_at"],
    }


def submit(deps, request_id: str, actor: Actor, data: dict) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action="change.submit", resource=f"product:{data['product_id']}", product_id=data["product_id"]) as out:
        require(actor, "change.request")
        with deps.pool.connection() as conn:
            product = repo.get_product(conn, data["product_id"])
            if product is None:
                raise GovError(404, "PRODUCT_NOT_FOUND", f"product {data['product_id']} is not registered")
            if product["owner"] != actor.user_id:
                raise GovError(403, "NOT_PRODUCT_OWNER", "only the accountable product owner requests changes")
            try:
                reassess = reassessments_for(data["change_type"])
            except RuleViolation as exc:
                raise GovError(422, "INVALID_CHANGE_TYPE", str(exc)) from exc
            change_id = repo.insert_change(conn, data, actor.user_id, reassess)
            # A submitted change blocks the production gate while it is pending; the evidence it reassesses is
            # superseded only on approval, so a rejected change leaves the product's evidence untouched.
            if product["lifecycle_state"] in ("live", "approved"):
                repo.set_lifecycle(conn, data["product_id"], "in_review")
            out.detail.update({"change_id": change_id, "change_type": data["change_type"], "reassessments": reassess})
            return _out(repo.get_change(conn, change_id))


def decide(deps, request_id: str, actor: Actor, change_id: str, decision: str) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action=f"change.{decision}", resource=f"change:{change_id}") as out:
        require(actor, "change.decide")
        with deps.pool.connection() as conn:
            row = repo.get_change(conn, change_id)
            if row is None:
                raise GovError(404, "CHANGE_NOT_FOUND", f"change {change_id} does not exist")
            product = repo.get_product(conn, row["product_id"])
            material = product["criticality"] in ("high", "critical")
            out.detail.update({"product_id": row["product_id"], "material": material})
            verdict = can_approve_change(
                approver_id=actor.user_id, approver_roles=set(actor.roles), requester_id=row["requested_by"],
                product_owner_id=product["owner"], material=material,
            )
            if not verdict.allowed:
                raise GovError(403, verdict.reason_code, verdict.message)
            if row["status"] != "submitted":
                raise GovError(409, "NOT_PENDING", f"change is {row['status']}")
            status = "approved" if decision == "approve" else "rejected"
            updated = repo.set_change_status(conn, change_id, status, actor.user_id)
            if status == "approved":
                repo.mark_reassessment_required(conn, row["product_id"], list(row["required_reassessments"]))
                out.detail["superseded_controls"] = list(row["required_reassessments"])
            return _out(updated)


def deploy(deps, request_id: str, actor: Actor, change_id: str) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action="change.deploy", resource=f"change:{change_id}") as out:
        require(actor, "change.deploy")
        with deps.pool.connection() as conn:
            row = repo.get_change(conn, change_id)
            if row is None:
                raise GovError(404, "CHANGE_NOT_FOUND", f"change {change_id} does not exist")
            out.detail["product_id"] = row["product_id"]
            if row["status"] != "approved":
                raise GovError(409, "NOT_APPROVED", "only an approved change can be deployed")
            reassessed = repo.approved_change_reassessed(conn, row)
            incomplete = [c for c, v in reassessed.items() if not v["passed"]]
            out.detail["reassessment"] = reassessed
            if incomplete:
                raise GovError(409, "REASSESSMENT_INCOMPLETE", f"reassessment not passed for: {', '.join(incomplete)}")
            return _out(repo.set_change_status(conn, change_id, "deployed", None))


def list_changes(deps, actor: Actor, product_id: str | None) -> list[dict]:
    require(actor, "control.read")
    with deps.pool.connection() as conn:
        return [_out(r) for r in repo.list_changes(conn, product_id)]
