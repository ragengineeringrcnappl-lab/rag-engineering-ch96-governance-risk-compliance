"""Agent 5 - Exceptions. A product may waive a required control for a limited time, with rationale and
compensating controls. Material exceptions need a risk approver who is not the requester or the
product owner. An approved exception that passes its expiry becomes an `exception_expired` finding
(see repository.refresh_findings), and the control must be evidenced again.
"""

from __future__ import annotations

from app.governance import repository as repo
from app.governance.core import Actor, GovError, governed, require
from app.governance.rules import RuleViolation, validate_exception_window
from app.governance.sod import can_approve_exception


def _out(row: dict) -> dict:
    keys = ("exception_id", "product_id", "control_id", "requested_by", "rationale", "compensating_controls",
            "material", "requested_at", "expires_at", "approval_authority", "approver_id", "approved_at", "status")
    return {k: (list(row[k]) if k == "compensating_controls" else row[k]) for k in keys}


def request(deps, request_id: str, actor: Actor, data: dict) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action="exception.request", resource=f"control:{data['control_id']}",
                  product_id=data["product_id"]) as out:
        require(actor, "exception.request")
        with deps.pool.connection() as conn:
            product = repo.get_product(conn, data["product_id"])
            if product is None:
                raise GovError(404, "PRODUCT_NOT_FOUND", f"product {data['product_id']} is not registered")
            if data["control_id"] not in product["required_controls"]:
                raise GovError(422, "CONTROL_NOT_REQUIRED", f"{data['control_id']} is not required for this product")
            material = product["criticality"] in ("high", "critical")
            try:
                validate_exception_window(data["expires_in_days"], material, data.get("compensating_controls", []))
            except RuleViolation as exc:
                raise GovError(422, "EXCEPTION_INVALID", str(exc)) from exc
            authority = "risk_approver" if material else "risk_approver or compliance_officer"
            exception_id = repo.insert_exception(conn, data, actor.user_id, material, authority)
            out.detail.update({"exception_id": exception_id, "material": material, "expires_in_days": data["expires_in_days"]})
            return _out(repo.get_exception(conn, exception_id))


def decide(deps, request_id: str, actor: Actor, exception_id: str, decision: str) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action=f"exception.{decision}", resource=f"exception:{exception_id}") as out:
        require(actor, "exception.decide")
        with deps.pool.connection() as conn:
            row = repo.get_exception(conn, exception_id)
            if row is None:
                raise GovError(404, "EXCEPTION_NOT_FOUND", f"exception {exception_id} does not exist")
            product = repo.get_product(conn, row["product_id"])
            out.detail.update({"product_id": row["product_id"], "material": row["material"]})
            if row["status"] != "requested":
                raise GovError(409, "NOT_PENDING", f"exception is {row['status']}, not awaiting a decision")
            if decision == "approve":
                verdict = can_approve_exception(
                    approver_id=actor.user_id, approver_roles=set(actor.roles), requester_id=row["requested_by"],
                    product_owner_id=product["owner"], material=row["material"],
                )
                if not verdict.allowed:
                    raise GovError(403, verdict.reason_code, verdict.message)
                new_status = "approved"
            else:
                new_status = "rejected"
            updated = repo.decide_exception(conn, exception_id, actor.user_id, new_status)
            return _out(updated)


def list_exceptions(deps, actor: Actor, product_id: str | None) -> list[dict]:
    require(actor, "control.read")
    with deps.pool.connection() as conn:
        return [_out(r) for r in repo.list_exceptions(conn, product_id)]
