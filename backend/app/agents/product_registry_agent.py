"""Agent 1 - Product registry. Registers RAG products, classifies criticality, selects the required
controls and moves products through their lifecycle. A move to `live` runs the production gate.
"""

from __future__ import annotations

from app.governance import repository as repo
from app.governance.core import Actor, GovError, governed, require
from app.governance.gate import GateResult
from app.governance.rules import RuleViolation, required_controls_for, validate_transition


def _gate_error(result: GateResult) -> GovError:
    return GovError(409, "GATE_BLOCKED", "production gate blocked: " + "; ".join(result.blockers[:6]))


def register(deps, request_id: str, actor: Actor, data: dict) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action="product.register", resource=f"product:{data['product_id']}",
                  product_id=data["product_id"]) as out:
        require(actor, "product.register")
        with deps.pool.connection() as conn:
            if repo.get_product(conn, data["product_id"]):
                raise GovError(409, "PRODUCT_EXISTS", f"product {data['product_id']} is already registered")
            repo.insert_product(conn, data, owner_id=actor.user_id)
            out.detail.update({"owner": actor.user_id, "lifecycle_state": "draft"})
            return repo.get_product(conn, data["product_id"])


def classify(deps, request_id: str, actor: Actor, product_id: str, criticality: str) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action="product.classify", resource=f"product:{product_id}", product_id=product_id) as out:
        require(actor, "product.update")
        with deps.pool.connection() as conn:
            product = repo.get_product(conn, product_id)
            if product is None:
                raise GovError(404, "PRODUCT_NOT_FOUND", f"product {product_id} is not registered")
            if product["owner"] != actor.user_id:
                raise GovError(403, "NOT_PRODUCT_OWNER", "only the accountable product owner can classify the product")
            if product["lifecycle_state"] not in ("draft", "assessing", "evidence_pending"):
                raise GovError(409, "LIFECYCLE_LOCKED", "criticality can only change before a product is reviewed")
            try:
                required = required_controls_for(criticality, repo.list_controls(conn))
            except RuleViolation as exc:
                raise GovError(422, "INVALID_CRITICALITY", str(exc)) from exc
            repo.set_criticality(conn, product_id, criticality, required)
            if product["lifecycle_state"] == "draft":
                repo.set_lifecycle(conn, product_id, "assessing")
            repo.set_lifecycle(conn, product_id, "evidence_pending")
            out.detail.update({"criticality": criticality, "required_controls": required})
            return repo.get_product(conn, product_id)


def transition(deps, request_id: str, actor: Actor, product_id: str, target: str) -> dict:
    action = f"product.lifecycle.{target}"
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor, action=action,
                  resource=f"product:{product_id}", product_id=product_id) as out:
        with deps.pool.connection() as conn:
            product = repo.get_product(conn, product_id)
            if product is None:
                raise GovError(404, "PRODUCT_NOT_FOUND", f"product {product_id} is not registered")
            try:
                validate_transition(product["lifecycle_state"], target)
            except RuleViolation as exc:
                raise GovError(409, "ILLEGAL_TRANSITION", str(exc)) from exc
            if target == "live":
                require(actor, "product.lifecycle")
                facts = repo.gate_facts(conn, product_id)
                result = facts["gate"]
                out.detail["gate"] = result.as_dict()
                if deps.flags["enforce_production_gate"] and not result.passed:
                    raise _gate_error(result)
            elif target == "approved":
                require(actor, "risk.accept")
            else:
                require(actor, "product.update")
            repo.set_lifecycle(conn, product_id, target)
            out.detail.update({"from": product["lifecycle_state"], "to": target})
            return repo.get_product(conn, product_id)
