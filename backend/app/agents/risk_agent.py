"""Agent 4 - Risk register. Creates risks with inherent ratings, enforces that every material risk has an
owner, a treatment and a review date, filters restricted risks by clearance (ABAC), and records
risk acceptance under separation of duties.
"""

from __future__ import annotations

from datetime import date

from app.governance import repository as repo
from app.governance.core import Actor, GovError, governed, require
from app.governance.rules import RuleViolation, inherent_score, is_material, rating_for, risk_is_overdue, validate_risk_fields
from app.governance.sod import can_accept_risk
from app.security.rbac import can_read_classification, has_permission


def _out(row: dict, today: date) -> dict:
    return {
        "risk_id": row["risk_id"],
        "product_id": row["product_id"],
        "scenario": row["scenario"],
        "category": row["category"],
        "likelihood": row["likelihood"],
        "impact": row["impact"],
        "inherent_score": row["inherent_score"],
        "inherent_rating": row["inherent_rating"],
        "controls": list(row["controls"]),
        "residual_score": row["residual_score"],
        "residual_rating": row["residual_rating"],
        "owner_id": row["owner_id"],
        "treatment": row["treatment"],
        "due_date": row["due_date"],
        "status": row["status"],
        "material": row["material"],
        "classification": row["classification"],
        "accepted_by": row["accepted_by"],
        "accepted_at": row["accepted_at"],
        "overdue": risk_is_overdue(row["due_date"], row["status"], today),
    }


def create(deps, request_id: str, actor: Actor, data: dict) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action="risk.create", resource="risk:new", product_id=data["product_id"]) as out:
        require(actor, "risk.create")
        score = inherent_score(data["likelihood"], data["impact"])
        material = is_material(rating_for(score))
        try:
            validate_risk_fields(owner_id=data["owner_id"], treatment=data["treatment"], due_date=data["due_date"], material=material)
        except RuleViolation as exc:
            raise GovError(422, "RISK_INCOMPLETE", str(exc)) from exc
        with deps.pool.connection() as conn:
            product = repo.get_product(conn, data["product_id"])
            if product is None:
                raise GovError(404, "PRODUCT_NOT_FOUND", f"product {data['product_id']} is not registered")
            known = set(repo.control_map(conn))
            unknown = [c for c in data.get("controls", []) if c not in known]
            if unknown:
                raise GovError(422, "UNKNOWN_CONTROL", f"unknown control ids: {', '.join(unknown)}")
            risk_id = repo.insert_risk(conn, data)
            out.detail.update({"risk_id": risk_id, "inherent_score": score, "material": material})
            return _out(repo.get_risk(conn, risk_id), date.today())


def list_risks(deps, actor: Actor, product_id: str | None) -> list[dict]:
    require(actor, "control.read")
    today = date.today()
    with deps.pool.connection() as conn:
        rows = repo.list_risks(conn, product_id)
    visible = []
    for row in rows:
        if row["classification"] == "restricted" and not has_permission(actor.roles, "restricted.read") \
                and not can_read_classification(actor.clearance, "restricted"):
            continue
        visible.append(_out(row, today))
    return visible


def accept(deps, request_id: str, actor: Actor, risk_id: str, residual: tuple[int, int] | None) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action="risk.accept", resource=f"risk:{risk_id}") as out:
        require(actor, "risk.accept")
        with deps.pool.connection() as conn:
            row = repo.get_risk(conn, risk_id)
            if row is None:
                raise GovError(404, "RISK_NOT_FOUND", f"risk {risk_id} does not exist")
            product = repo.get_product(conn, row["product_id"])
            out.detail.update({"product_id": row["product_id"], "material": row["material"]})
            verdict = can_accept_risk(
                approver_id=actor.user_id, approver_roles=set(actor.roles), risk_owner_id=row["owner_id"],
                product_owner_id=product["owner"], material=row["material"],
            )
            if not verdict.allowed:
                raise GovError(403, verdict.reason_code, verdict.message)
            if row["status"] == "accepted":
                raise GovError(409, "ALREADY_ACCEPTED", "this risk is already accepted")
            updated = repo.accept_risk(conn, risk_id, actor.user_id, residual)
            out.detail["residual_rating"] = updated["residual_rating"]
            return _out(updated, date.today())
